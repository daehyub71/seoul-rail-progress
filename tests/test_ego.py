"""pipeline.ego 테스트 — 브라우저는 부르지 않는다(가짜 실행 함수)."""

from __future__ import annotations

import datetime
import json
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from pipeline import ego
from pipeline.youtube import Candidate, YoutubeError, collect, parse_search

AS_OF = datetime.date(2026, 11, 29)


class FakeRunner:
    """정해 둔 결과를 차례로 돌려주고 받은 작업을 적어 둔다."""

    def __init__(self, *results: dict[str, Any]) -> None:
        self.results = list(results)
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, script: str, job: Mapping[str, Any], limit_s: int) -> dict[str, Any]:
        self.calls.append((script, dict(job)))
        return self.results.pop(0)


def video(vid: str, published: str) -> dict[str, str]:
    return {
        "id": vid,
        "title": f"제목 {vid}",
        "channel": "채널",
        "published": published,
        "description": "설명",
    }


def oembed(
    url: str, headers: Mapping[str, str], data: bytes | None, timeout: float
) -> tuple[int, bytes]:
    assert "youtube.com/oembed" in url
    assert "x-goog-api-key" not in headers
    return 200, json.dumps({"title": "실제 제목", "author_name": "실제 채널"}).encode()


def test_search_drops_old_videos_and_sorts_newest_first() -> None:
    runner = FakeRunner(
        {
            "videos": [
                video("old", "2025-12-05T02:15:05-08:00"),
                video("edge", "2026-10-29T00:00:00+00:00"),
                video("new", "2026-11-27T20:00:00-08:00"),
                video("bad", "모름"),
            ]
        }
    )
    found = parse_search(ego.EgoClient(AS_OF, runner=runner).search("신안산선"))
    # 게시일은 UTC 로 바꾼다 (11-27 20:00 -08:00 → 11-28)
    assert [(c.id, c.published) for c in found] == [("new", "2026-11-28"), ("edge", "2026-10-29")]
    assert runner.calls[0][0] == ego.SEARCH_SCRIPT
    assert runner.calls[0][1]["query"] == "신안산선 공사"


def test_search_retries_once_then_fails() -> None:
    runner = FakeRunner({"error": "화면 오류"}, {"error": "화면 오류"})
    client = ego.EgoClient(AS_OF, runner=runner)
    with pytest.raises(YoutubeError, match="화면 오류"):
        client.search("신안산선")
    assert client.search_calls == 2


def test_blocked_page_is_not_retried() -> None:
    runner = FakeRunner({"blocked": "로그인이 풀렸다"})
    client = ego.EgoClient(AS_OF, runner=runner)
    with pytest.raises(ego.EgoBlockedError, match="직접 확인"):
        client.search("신안산선")
    assert client.search_calls == 1


def test_select_keeps_only_listed_ids_and_retries_bad_answer() -> None:
    items = [("sinansan", "신안산선", [Candidate("aaa", "제목", "채널", "2026-11-28", "")])]
    answer = {"sinansan": [{"id": "aaa", "why": "공사"}, {"id": "지어냄", "why": "x"}]}
    runner = FakeRunner({"text": "죄송합니다"}, {"text": json.dumps(answer)})
    client = ego.EgoClient(AS_OF, runner=runner)
    result, model = client.select_batch(items)
    assert [p.id for p in result["sinansan"][0]] == ["aaa"]
    assert result["sinansan"][1] == 1
    assert model == ego.GEMINI_WEB
    assert client.gemini_calls == 2


def test_collect_end_to_end_without_api(tmp_path: Path) -> None:
    runner = FakeRunner(
        {"videos": [video("aaa", "2026-11-28T00:00:00+00:00")]},
        {"text": json.dumps({"sinansan": [{"id": "aaa", "why": "공사"}]})},
    )
    client = ego.EgoClient(AS_OF, runner=runner, transport=oembed)
    report = collect([("sinansan", "신안산선")], client, tmp_path / "cache.json")
    assert report.failed == []
    assert report.videos["sinansan"][0]["title"] == "실제 제목"
    assert report.videos["sinansan"][0]["published"] == "2026-11-28"


def test_collect_stops_remaining_batches_when_gemini_is_blocked() -> None:
    lines = [(f"l{i}", f"노선{i}") for i in range(12)]
    found = [{"videos": [video(f"v{i}", "2026-11-28T00:00:00+00:00")]} for i in range(12)]
    runner = FakeRunner(*found, {"blocked": "로그인이 풀렸다"})
    report = collect(lines, ego.EgoClient(AS_OF, runner=runner, transport=oembed))
    assert len(report.select_failed) == 12
    assert [c[0] for c in runner.calls].count(ego.SELECT_SCRIPT) == 1


def test_run_ego_passes_values_by_file(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:  # noqa: ANN401
        assert cmd == ["ego-browser", "nodejs"]
        source = kw["input"]
        assert "__JOB__" not in source and "따옴표" not in source
        start = source.index("readFile(") + len("readFile(")
        job_path = json.loads(source[start : source.index(', "utf8")', start)])
        job = json.loads(Path(job_path).read_text(encoding="utf-8"))
        assert job["query"] == '따옴표 " 와 `백틱`'
        assert job["limit_ms"] == 5000
        assert kw["timeout"] > 5
        Path(job["out"]).write_text('{"videos": []}', encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    job = {"query": '따옴표 " 와 `백틱`'}
    assert ego.run_ego(ego.SEARCH_SCRIPT, job, 5) == {"videos": []}


@pytest.mark.parametrize("error", [FileNotFoundError(), subprocess.TimeoutExpired("x", 1)])
def test_run_ego_reports_launch_failure(monkeypatch: pytest.MonkeyPatch, error: Exception) -> None:
    def fake_run(*args: Any, **kw: Any) -> None:  # noqa: ANN401
        raise error

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(YoutubeError, match="실행 실패"):
        ego.run_ego(ego.SELECT_SCRIPT, {"prompt": "x"}, 5)
