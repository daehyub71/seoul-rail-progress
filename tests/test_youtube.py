"""pipeline.youtube — 유튜브 검색·Gemini 묶음 선별·실재 확인 (TASKS T2-5).

실제 호출은 하지 않는다. 전송 계층을 stub 으로 바꿔 호출 횟수와 내용을 본다.
"""

from __future__ import annotations

import json
import subprocess
import urllib.parse
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from pipeline import youtube
from pipeline.youtube import (
    GEMINI_FALLBACK_MODEL,
    GEMINI_MODEL,
    GEMINI_RETRY_DELAYS_S,
    MAX_PICKS,
    SEARCH_BUDGET,
    SELECT_BATCH_LINES,
    Candidate,
    Client,
    GeminiQuotaError,
    TransportError,
    YoutubeError,
    build_batch_prompt,
    collect,
    construction_lines,
    main,
    parse_batch_picks,
    parse_search,
    read_env_key,
    render_markdown,
    search_url,
)

YT_KEY = "yt-secret-key"
GM_KEY = "gm-secret-key"
QUOTA_BODY = json.dumps(
    {
        "error": {
            "code": 429,
            "message": "You exceeded your current quota, please check your plan and billing.",
        }
    }
).encode()


def _item(
    video_id: str, title: str = "제목", published: str = "2026-03-02T01:02:03Z"
) -> dict[str, Any]:
    return {
        "id": {"kind": "youtube#video", "videoId": video_id},
        "snippet": {
            "title": title,
            "channelTitle": "채널",
            "publishedAt": published,
            "description": "설명",
        },
    }


def _search_body(*ids: str) -> bytes:
    return json.dumps({"items": [_item(i, f"제목 {i}") for i in ids]}).encode()


def _gemini_body(answer: object) -> bytes:
    text = json.dumps(answer, ensure_ascii=False)
    return json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}}]}).encode()


def _oembed_body(title: str = "진짜 제목") -> bytes:
    return json.dumps({"title": title, "author_name": "진짜 채널"}).encode()


class _Stub:
    """호스트별 응답을 차례로 내주는 전송 stub. 요청을 모두 적어 둔다."""

    def __init__(
        self,
        search: list[Any] | None = None,
        gemini: list[Any] | None = None,
        oembed: Mapping[str, Any] | None = None,
    ) -> None:
        self.search = list(search or [])
        self.gemini = list(gemini or [])
        self.oembed = dict(oembed or {})
        self.calls: list[tuple[str, dict[str, str], bytes | None]] = []

    def __call__(
        self, url: str, headers: Mapping[str, str], data: bytes | None, timeout_s: float
    ) -> tuple[int, bytes]:
        self.calls.append((url, dict(headers), data))
        host = urllib.parse.urlsplit(url).netloc
        if host == "www.googleapis.com":
            out = self.search.pop(0)
        elif host == "generativelanguage.googleapis.com":
            out = self.gemini.pop(0)
        elif host == "www.youtube.com":
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            video_id = urllib.parse.parse_qs(urllib.parse.urlsplit(query["url"][0]).query)["v"][0]
            out = self.oembed.get(video_id, (200, _oembed_body()))
        else:  # pragma: no cover - 모르는 호스트면 테스트가 틀린 것
            raise AssertionError(url)
        if isinstance(out, Exception):
            raise out
        status, body = out
        return int(status), bytes(body)

    def count(self, host: str) -> int:
        return sum(1 for url, _, _ in self.calls if urllib.parse.urlsplit(url).netloc == host)


def _client(stub: _Stub, budget: int = SEARCH_BUDGET, sleeps: list[float] | None = None) -> Client:
    waits = sleeps if sleeps is not None else []
    return Client(
        youtube_key=YT_KEY,
        gemini_key=GM_KEY,
        transport=stub,
        search_budget=budget,
        sleep=waits.append,
    )


def _gemini_models(stub: _Stub) -> list[str]:
    """Gemini 로 간 요청의 모델 이름(호출 순서)."""
    return [
        url.rsplit("/", 1)[1].split(":")[0]
        for url, _, _ in stub.calls
        if urllib.parse.urlsplit(url).netloc == "generativelanguage.googleapis.com"
    ]


def _gemini_requests(stub: _Stub) -> list[str]:
    """Gemini 로 보낸 본문(호출 순서)."""
    return [
        data.decode("utf-8")
        for url, _, data in stub.calls
        if urllib.parse.urlsplit(url).netloc == "generativelanguage.googleapis.com"
        and data is not None
    ]


# ------------------------------------------------------------------- env 읽기
def test_youtube_read_env_key_reads_plain_and_quoted(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text('# 주석\nOTHER=1\nYOUTUBE_API_KEY="abc=def"\nexport GEMINI_API_KEY=xyz \n')
    assert read_env_key(env, "YOUTUBE_API_KEY") == "abc=def"
    assert read_env_key(env, "GEMINI_API_KEY") == "xyz"


def test_youtube_read_env_key_missing_does_not_leak_values(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("OTHER=topsecret\n")
    with pytest.raises(YoutubeError) as info:
        read_env_key(env, "YOUTUBE_API_KEY")
    assert "YOUTUBE_API_KEY" in str(info.value)
    assert "topsecret" not in str(info.value)


# ------------------------------------------------------------- 대상 노선 고르기
def test_youtube_construction_lines_only_stage_5_or_6() -> None:
    doc = {
        "lines": [
            {"id": "a", "name": "가선", "sections": [{"stage": 5}, {"stage": 2}]},
            {"id": "b", "name": "나선", "sections": [{"stage": 4}, {"stage": 3}]},
            {"id": "c", "name": "다선", "sections": [{"stage": 6}]},
            {"id": "d", "name": "라선", "sections": [{"stage": 7}, {"stage": 1}]},
        ]
    }
    assert construction_lines(doc) == [("a", "가선"), ("c", "다선")]


# --------------------------------------------------------------------- 검색
def test_youtube_search_url_has_query_conditions_and_no_key() -> None:
    url = search_url("신안산선")
    parts = urllib.parse.urlsplit(url)
    assert (parts.scheme, parts.netloc, parts.path) == (
        "https",
        "www.googleapis.com",
        "/youtube/v3/search",
    )
    assert urllib.parse.parse_qs(parts.query) == {
        "part": ["snippet"],
        "q": ["신안산선 공사"],
        "type": ["video"],
        "maxResults": ["15"],
        "order": ["date"],
        "publishedAfter": ["2025-12-01T00:00:00Z"],
        "regionCode": ["KR"],
        "relevanceLanguage": ["ko"],
    }
    assert "key" not in urllib.parse.parse_qs(parts.query)


def test_youtube_parse_search_unescapes_and_dedupes() -> None:
    payload = {
        "items": [
            _item("aaa", "신안산선 &quot;현장&quot; &#39;11월&#39;"),
            _item("aaa", "중복"),
            {"id": {"kind": "youtube#channel", "channelId": "x"}, "snippet": {}},
            _item("bbb", "두 번째", "2025-12-05T00:00:00Z"),
        ]
    }
    got = parse_search(payload)
    assert [c.id for c in got] == ["aaa", "bbb"]
    assert got[0].title == "신안산선 \"현장\" '11월'"
    assert got[0].channel == "채널"
    assert got[0].published == "2026-03-02"
    assert got[1].published == "2025-12-05"


def test_youtube_parse_search_drops_older_than_cutoff() -> None:
    payload = {"items": [_item("old", "옛", "2025-11-30T23:59:59Z"), _item("new", "새")]}
    assert [c.id for c in parse_search(payload)] == ["new"]


def test_youtube_client_search_sends_key_in_header_only() -> None:
    stub = _Stub(search=[(200, _search_body("aaa"))])
    client = _client(stub)
    payload = client.search("신안산선")
    assert [i["id"]["videoId"] for i in payload["items"]] == ["aaa"]
    url, headers, data = stub.calls[0]
    assert headers["x-goog-api-key"] == YT_KEY
    assert YT_KEY not in url and data is None
    assert client.search_calls == 1


def test_youtube_client_search_retries_once_then_stops() -> None:
    stub = _Stub(search=[TransportError("down"), (503, b"{}"), (200, _search_body("aaa"))])
    client = _client(stub)
    with pytest.raises(YoutubeError):
        client.search("신안산선")
    assert client.search_calls == 2
    assert len(stub.search) == 1  # 세 번째는 부르지 않았다


def test_youtube_client_search_retry_succeeds() -> None:
    stub = _Stub(search=[TransportError("down"), (200, _search_body("aaa"))])
    client = _client(stub)
    assert client.search("신안산선")["items"]
    assert client.search_calls == 2


def test_youtube_client_search_quota_error_is_not_retried_and_hides_key() -> None:
    body = json.dumps(
        {"error": {"code": 403, "message": f"quotaExceeded for {YT_KEY}", "errors": []}}
    ).encode()
    stub = _Stub(search=[(403, body), (200, _search_body("aaa"))])
    client = _client(stub)
    with pytest.raises(YoutubeError) as info:
        client.search("신안산선")
    assert client.search_calls == 1
    assert "403" in str(info.value)
    assert YT_KEY not in str(info.value)


def test_youtube_client_search_budget_is_enforced_before_calling() -> None:
    stub = _Stub(search=[(200, _search_body("a")), (200, _search_body("b"))])
    client = _client(stub, budget=1)
    client.search("가선")
    with pytest.raises(YoutubeError, match="한도"):
        client.search("나선")
    assert stub.count("www.googleapis.com") == 1


def test_youtube_search_budget_default_is_30() -> None:
    assert SEARCH_BUDGET == 30
    assert MAX_PICKS == 5


# --------------------------------------------------------------------- 선별
def _cands(*ids: str) -> list[Candidate]:
    return [Candidate(i, f"제목 {i}", "채널", "2026-03-02", "설명") for i in ids]


def _batch(*line_ids: str) -> list[tuple[str, str, list[Candidate]]]:
    """노선마다 후보 'aaa' 하나씩 있는 묶음."""
    return [(lid, f"노선 {lid}", _cands("aaa")) for lid in line_ids]


def test_youtube_select_batch_size_is_ten() -> None:
    assert SELECT_BATCH_LINES == 10


def test_youtube_build_batch_prompt_lists_every_line_and_candidate() -> None:
    items = [("line-a", "가선", _cands("aaa", "bbb")), ("line-b", "나선", _cands("ccc"))]
    prompt = build_batch_prompt(items)
    assert "가선" in prompt and "나선" in prompt
    assert '"line_id": "line-a"' in prompt and '"line_id": "line-b"' in prompt
    assert '"id": "aaa"' in prompt and '"id": "bbb"' in prompt and '"id": "ccc"' in prompt
    assert "최대 5개" in prompt
    assert "분양" in prompt
    assert "모든 line_id" in prompt or "입력의 모든" in prompt


def test_youtube_parse_batch_picks_per_line_drops_outside_ids_and_caps() -> None:
    items = [
        ("L1", "가선", _cands("a", "b", "c", "d", "e", "f", "g")),
        ("L2", "나선", _cands("h")),
    ]
    picks = [{"id": i, "why": f"이유 {i}"} for i in ("a", "ZZZ", "b", "a", "c", "d", "e", "f")]
    payload = json.loads(_gemini_body({"L1": picks, "L2": [{"id": "h"}]}))
    got = parse_batch_picks(payload, items)
    kept, dropped = got["L1"]
    assert [p.id for p in kept] == ["a", "b", "c", "d", "e"]
    assert kept[0].why == "이유 a"
    assert dropped == 1
    assert [p.id for p in got["L2"][0]] == ["h"]


def test_youtube_parse_batch_picks_omits_missing_or_non_list_lines() -> None:
    items = [
        ("L1", "가선", _cands("a")),
        ("L2", "나선", _cands("b")),
        ("L3", "다선", _cands("c")),
    ]
    payload = json.loads(_gemini_body({"L1": [{"id": "a"}], "L2": "없음", "XX": []}))
    got = parse_batch_picks(payload, items)
    assert set(got) == {"L1"}


def test_youtube_parse_batch_picks_accepts_fenced_json() -> None:
    text = '```json\n{"L1": ["a", {"id": "b"}]}\n```'
    payload = {"candidates": [{"content": {"parts": [{"text": text}]}}]}
    got = parse_batch_picks(payload, [("L1", "가선", _cands("a", "b"))])
    assert [p.id for p in got["L1"][0]] == ["a", "b"]
    assert got["L1"][1] == 0


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"candidates": []},
        {"candidates": [{"content": {"parts": [{"text": "고를 것이 없습니다"}]}}]},
        {"candidates": [{"content": {"parts": [{"text": '["a"]'}]}}]},
    ],
)
def test_youtube_parse_batch_picks_rejects_unusable_answer(payload: dict[str, Any]) -> None:
    with pytest.raises(YoutubeError):
        parse_batch_picks(payload, [("L1", "가선", _cands("a"))])


def test_youtube_client_select_batch_posts_once_without_search_tool() -> None:
    stub = _Stub(
        gemini=[(200, _gemini_body({"line-a": [{"id": "aaa", "why": "현장"}], "line-b": []}))]
    )
    client = _client(stub)
    items = [("line-a", "가선", _cands("aaa", "bbb")), ("line-b", "나선", _cands("ccc"))]
    got, model = client.select_batch(items)
    assert [p.id for p in got["line-a"][0]] == ["aaa"] and got["line-a"][1] == 0
    assert got["line-b"] == ([], 0)
    assert model == GEMINI_MODEL
    url, headers, data = stub.calls[0]
    assert url.endswith(f"/v1beta/models/{GEMINI_MODEL}:generateContent")
    assert GEMINI_MODEL == "gemini-3.8-flash"
    assert headers["x-goog-api-key"] == GM_KEY and GM_KEY not in url
    assert data is not None
    body = json.loads(data)
    assert "tools" not in body
    assert GM_KEY not in data.decode()
    assert client.gemini_calls == 1


def test_youtube_gemini_retry_schedule_and_fallback_model() -> None:
    assert GEMINI_RETRY_DELAYS_S == (20.0, 40.0, 80.0)
    assert GEMINI_FALLBACK_MODEL == "gemini-flash-latest"


def test_youtube_select_batch_waits_20_40_80_on_503_and_429() -> None:
    stub = _Stub(
        gemini=[(503, b"{}"), (429, b"{}"), (503, b"{}"), (200, _gemini_body({"line-a": ["aaa"]}))]
    )
    sleeps: list[float] = []
    client = _client(stub, sleeps=sleeps)
    got, model = client.select_batch(_batch("line-a"))
    assert [p.id for p in got["line-a"][0]] == ["aaa"]
    assert sleeps == [20.0, 40.0, 80.0]
    assert client.gemini_calls == 4
    assert model == GEMINI_MODEL
    assert _gemini_models(stub) == [GEMINI_MODEL] * 4


def test_youtube_select_batch_quota_429_is_not_retried_and_stops_after_fallback() -> None:
    stub = _Stub(gemini=[(429, QUOTA_BODY), (429, QUOTA_BODY)])
    sleeps: list[float] = []
    client = _client(stub, sleeps=sleeps)
    with pytest.raises(GeminiQuotaError):
        client.select_batch(_batch("line-a"))
    assert sleeps == []
    assert _gemini_models(stub) == [GEMINI_MODEL, GEMINI_FALLBACK_MODEL]
    assert client.gemini_calls == 2


def test_youtube_select_batch_quota_then_fallback_model_answers() -> None:
    stub = _Stub(gemini=[(429, QUOTA_BODY), (200, _gemini_body({"line-a": ["aaa"]}))])
    sleeps: list[float] = []
    client = _client(stub, sleeps=sleeps)
    got, model = client.select_batch(_batch("line-a"))
    assert model == GEMINI_FALLBACK_MODEL
    assert sleeps == []
    assert [p.id for p in got["line-a"][0]] == ["aaa"]


def test_youtube_select_batch_503_waits_then_retry_succeeds() -> None:
    stub = _Stub(gemini=[(503, b"{}"), (200, _gemini_body({"line-a": ["aaa"]}))])
    sleeps: list[float] = []
    client = _client(stub, sleeps=sleeps)
    got, model = client.select_batch(_batch("line-a"))
    assert [p.id for p in got["line-a"][0]] == ["aaa"]
    assert sleeps == [20.0]
    assert model == GEMINI_MODEL
    assert client.gemini_calls == 2


def test_youtube_client_select_batch_switches_model_once_after_three_retries() -> None:
    stub = _Stub(gemini=[(503, b"{}")] * 4 + [(200, _gemini_body({"line-a": ["aaa"]}))])
    sleeps: list[float] = []
    client = _client(stub, sleeps=sleeps)
    got, model = client.select_batch(_batch("line-a"))
    assert [p.id for p in got["line-a"][0]] == ["aaa"]
    assert model == GEMINI_FALLBACK_MODEL
    assert sleeps == [20.0, 40.0, 80.0]
    assert _gemini_models(stub) == [GEMINI_MODEL] * 4 + [GEMINI_FALLBACK_MODEL]
    assert client.gemini_calls == 5


def test_youtube_client_select_batch_gives_up_after_fallback_model_fails() -> None:
    stub = _Stub(gemini=[(503, b"{}")] * 5 + [(200, _gemini_body({"line-a": ["aaa"]}))])
    sleeps: list[float] = []
    client = _client(stub, sleeps=sleeps)
    with pytest.raises(YoutubeError, match="503"):
        client.select_batch(_batch("line-a"))
    assert client.gemini_calls == 5
    assert len(stub.gemini) == 1  # 여섯 번째는 부르지 않았다
    assert sleeps == [20.0, 40.0, 80.0]


def test_youtube_client_select_batch_transport_error_follows_same_schedule() -> None:
    stub = _Stub(gemini=[TransportError("down"), (200, _gemini_body({"line-a": ["aaa"]}))])
    sleeps: list[float] = []
    client = _client(stub, sleeps=sleeps)
    assert client.select_batch(_batch("line-a"))[1] == GEMINI_MODEL
    assert sleeps == [20.0]


@pytest.mark.parametrize("first", [(400, b"{}"), (200, b"not json")])
def test_youtube_client_select_batch_other_failure_goes_to_fallback_without_waiting(
    first: tuple[int, bytes],
) -> None:
    stub = _Stub(gemini=[first, (200, _gemini_body({"line-a": ["aaa"]}))])
    sleeps: list[float] = []
    client = _client(stub, sleeps=sleeps)
    assert client.select_batch(_batch("line-a"))[1] == GEMINI_FALLBACK_MODEL
    assert sleeps == []
    assert client.gemini_calls == 2


# ----------------------------------------------------------------- 실재 확인
def test_youtube_client_lookup_returns_oembed_title_or_none() -> None:
    stub = _Stub(oembed={"gone": (404, b"Not Found"), "odd": (200, b"<html>")})
    client = _client(stub)
    assert client.lookup("live") == ("진짜 제목", "진짜 채널")
    assert client.lookup("gone") is None
    assert client.lookup("odd") is None
    url, headers, _ = stub.calls[0]
    assert url.startswith("https://www.youtube.com/oembed?")
    assert "x-goog-api-key" not in headers


def test_youtube_client_lookup_retries_transport_error_once() -> None:
    class _Flaky(_Stub):
        def __call__(
            self, url: str, headers: Mapping[str, str], data: bytes | None, timeout_s: float
        ) -> tuple[int, bytes]:
            self.calls.append((url, dict(headers), data))
            raise TransportError("down")

    stub = _Flaky()
    assert _client(stub).lookup("live") is None
    assert len(stub.calls) == 2


# ------------------------------------------------------------------- 전체 흐름
def test_youtube_collect_one_search_per_line_and_filters() -> None:
    stub = _Stub(
        search=[(200, _search_body("a1", "a2", "a3")), (200, _search_body("b1"))],
        gemini=[
            (
                200,
                _gemini_body(
                    {
                        "line-a": [{"id": "a1", "why": "현장"}, {"id": "a3"}, {"id": "없는id"}],
                        "line-b": [],
                    }
                ),
            ),
        ],
        oembed={"a3": (404, b"")},
    )
    client = _client(stub)
    report = collect([("line-a", "가선"), ("line-b", "나선")], client)
    assert stub.count("www.googleapis.com") == 2
    assert stub.count("generativelanguage.googleapis.com") == 1
    assert report.search_calls == 2
    assert report.videos == {
        "line-a": [
            {
                "title": "진짜 제목",
                "channel": "진짜 채널",
                "url": "https://www.youtube.com/watch?v=a1",
                "published": "2026-03-02",
            }
        ],
        "line-b": [],
    }
    a, b = report.lines
    assert (a.candidates, a.outside_list, a.not_found, a.error) == (3, 1, 1, None)
    assert (b.candidates, len(b.picks), b.error) == (1, 0, None)
    assert report.failed == []


def test_youtube_collect_skips_gemini_when_no_candidates() -> None:
    stub = _Stub(search=[(200, _search_body())])
    report = collect([("line-a", "가선")], _client(stub))
    assert report.videos == {"line-a": []}
    assert stub.count("generativelanguage.googleapis.com") == 0


def test_youtube_collect_stops_after_failed_search() -> None:
    stub = _Stub(
        search=[(200, _search_body("a1")), (500, b"{}"), (500, b"{}"), (200, _search_body("c1"))],
        gemini=[(200, _gemini_body({"line-a": [{"id": "a1"}]}))],
    )
    report = collect([("line-a", "가선"), ("line-b", "나선"), ("line-c", "다선")], _client(stub))
    assert report.search_calls == 3
    assert stub.count("www.googleapis.com") == 3  # 다선은 부르지 않았다
    assert list(report.videos) == ["line-a"]
    assert report.failed == ["line-b", "line-c"]
    assert report.lines[1].error is not None
    assert report.lines[2].error == "앞 노선에서 멈춰 시도하지 않음"


def test_youtube_collect_batches_ten_lines_per_gemini_call() -> None:
    lines = [(f"l{i}", f"노선{i}") for i in range(12)]
    stub = _Stub(
        search=[(200, _search_body(f"v{i}")) for i in range(12)],
        gemini=[
            (200, _gemini_body({f"l{i}": [] for i in range(10)})),
            (200, _gemini_body({"l10": [], "l11": []})),
        ],
    )
    report = collect(lines, _client(stub))
    assert stub.count("generativelanguage.googleapis.com") == 2
    assert report.gemini_calls == 2
    assert report.failed == []
    assert len(report.lines) == 12


def test_youtube_collect_quota_stops_further_batches_and_fails_unselected_lines(
    tmp_path: Path,
) -> None:
    cache = tmp_path / "cache.json"
    lines = [(f"l{i}", f"노선{i}") for i in range(12)]
    stub = _Stub(
        search=[(200, _search_body(f"v{i}")) for i in range(12)],
        gemini=[(429, QUOTA_BODY), (429, QUOTA_BODY)],
    )
    report = collect(lines, _client(stub), cache_path=cache)
    assert stub.count("generativelanguage.googleapis.com") == 2  # 두 번째 묶음은 부르지 않았다
    assert report.failed == [lid for lid, _ in lines]
    assert all(
        r.error is not None and r.error.startswith("선별 실패") and "HTTP 429" in r.error
        for r in report.lines
    )
    saved = json.loads(cache.read_text(encoding="utf-8"))
    assert len(saved["searches"]) == 12 and saved["selections"] == {}
    assert report.search_calls == 12


def test_youtube_collect_uses_cache_instead_of_searching_again(tmp_path: Path) -> None:
    cache = tmp_path / "cache.json"
    lines = [("line-a", "가선")]
    first = _Stub(
        search=[(200, _search_body("a1"))], gemini=[(200, _gemini_body({"line-a": ["a1"]}))]
    )
    collect(lines, _client(first), cache_path=cache)
    saved = json.loads(cache.read_text(encoding="utf-8"))
    assert saved["search_calls"] == 1 and saved["gemini_calls"] == 1
    assert saved["searches"]["line-a"]["query"] == "가선 공사"
    assert [c["id"] for c in saved["searches"]["line-a"]["candidates"]] == ["a1"]
    second = _Stub()
    report = collect(lines, _client(second), cache_path=cache)
    assert second.count("www.googleapis.com") == 0
    assert second.count("generativelanguage.googleapis.com") == 0
    assert report.search_calls == 0 and report.cached == ["line-a"]
    assert (report.total_search_calls, report.total_gemini_calls) == (1, 1)
    assert len(report.videos["line-a"]) == 1


def test_youtube_collect_skips_lines_already_selected_in_batch(tmp_path: Path) -> None:
    cache = tmp_path / "cache.json"
    first = _Stub(
        search=[(200, _search_body("a1"))], gemini=[(200, _gemini_body({"line-a": ["a1"]}))]
    )
    collect([("line-a", "가선")], _client(first), cache_path=cache)
    second = _Stub(
        search=[(200, _search_body("b1"))], gemini=[(200, _gemini_body({"line-b": ["b1"]}))]
    )
    report = collect([("line-a", "가선"), ("line-b", "나선")], _client(second), cache_path=cache)
    assert second.count("www.googleapis.com") == 1
    (request,) = _gemini_requests(second)
    assert "line-a" not in request and "가선" not in request
    assert "line-b" in request
    assert len(report.videos["line-a"]) == 1
    assert len(report.videos["line-b"]) == 1


def test_youtube_collect_fails_only_lines_missing_from_answer() -> None:
    stub = _Stub(
        search=[(200, _search_body("a1")), (200, _search_body("b1"))],
        gemini=[(200, _gemini_body({"line-a": ["a1"]}))],
    )
    report = collect([("line-a", "가선"), ("line-b", "나선")], _client(stub))
    a, b = report.lines
    assert a.error is None and len(a.picks) == 1
    assert b.error == "선별 실패 — 응답에 이 노선이 없다"
    assert report.failed == ["line-b"]
    assert list(report.videos) == ["line-a"]


def test_youtube_collect_keeps_search_when_selection_fails_and_moves_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(youtube, "SELECT_BATCH_LINES", 1)  # 노선마다 한 묶음
    cache = tmp_path / "cache.json"
    lines = [("line-a", "가선"), ("line-b", "나선")]
    first = _Stub(
        search=[(200, _search_body("a1", "a2")), (200, _search_body("b1"))],
        gemini=[(503, b"{}")] * 5
        + [(200, _gemini_body({"line-b": [{"id": "b1", "why": "현장"}]}))],
    )
    report = collect(lines, _client(first), cache_path=cache)
    a, b = report.lines
    assert a.error is not None and a.error.startswith("선별 실패")
    assert a.candidates == 2 and a.picks == []
    assert b.error is None and len(b.picks) == 1  # 멈추지 않고 다음 노선으로 갔다
    assert report.failed == ["line-a"]
    assert list(report.videos) == ["line-b"]  # 선별 못 한 노선은 싣지 않는다
    assert (report.search_calls, report.gemini_calls) == (2, 6)
    # 다시 실행 — 검색은 부르지 않고 실패한 노선만 다시 선별한다
    second = _Stub(gemini=[(200, _gemini_body({"line-a": ["a2", "없는id"]}))])
    report = collect(lines, _client(second), cache_path=cache)
    assert second.count("www.googleapis.com") == 0
    assert second.count("generativelanguage.googleapis.com") == 1
    assert report.failed == []
    assert report.lines[0].outside_list == 1
    assert report.lines[1].picks[0][1] == "현장"
    assert report.videos["line-a"][0]["url"] == "https://www.youtube.com/watch?v=a2"
    assert (report.search_calls, report.total_search_calls) == (0, 2)
    assert (report.gemini_calls, report.total_gemini_calls) == (1, 7)
    assert report.cached == ["line-a", "line-b"]


def test_youtube_collect_saves_search_before_selection_can_fail(tmp_path: Path) -> None:
    cache = tmp_path / "cache.json"

    class _Boom(_Stub):
        def __call__(
            self, url: str, headers: Mapping[str, str], data: bytes | None, timeout_s: float
        ) -> tuple[int, bytes]:
            if "generativelanguage" in url:
                raise KeyboardInterrupt
            return super().__call__(url, headers, data, timeout_s)

    stub = _Boom(search=[(200, _search_body("a1"))])
    with pytest.raises(KeyboardInterrupt):
        collect([("line-a", "가선")], _client(stub), cache_path=cache)
    saved = json.loads(cache.read_text(encoding="utf-8"))
    assert "line-a" in saved["searches"] and saved["search_calls"] == 1


def test_youtube_collect_budget_counts_earlier_runs(tmp_path: Path) -> None:
    cache = tmp_path / "cache.json"
    first = _Stub(search=[(200, _search_body("a1"))], gemini=[(200, _gemini_body({"line-a": []}))])
    collect([("line-a", "가선")], _client(first, budget=2), cache_path=cache)
    # 누계 1회 + 새 노선 2개 = 3회 > 상한 2회 → 아무것도 부르지 않는다
    second = _Stub()
    with pytest.raises(YoutubeError, match="한도"):
        collect(
            [("line-a", "가선"), ("line-b", "나선"), ("line-c", "다선")],
            _client(second, budget=2),
            cache_path=cache,
        )
    assert second.calls == []
    # 새 노선 1개는 된다. 실패해서 다시 해 보려 해도 누계 상한에서 막힌다
    third = _Stub(search=[(500, b"{}"), (200, _search_body("b1"))])
    report = collect(
        [("line-a", "가선"), ("line-b", "나선")], _client(third, budget=2), cache_path=cache
    )
    assert third.count("www.googleapis.com") == 1
    assert report.total_search_calls == 2
    assert report.lines[1].error is not None
    assert json.loads(cache.read_text(encoding="utf-8"))["search_calls"] == 2


def test_youtube_collect_cached_candidates_never_published_without_selection(
    tmp_path: Path,
) -> None:
    cache = tmp_path / "cache.json"
    lines = [("line-a", "가선")]
    for _ in range(2):
        stub = _Stub(search=[(200, _search_body("a1"))], gemini=[(503, b"{}")] * 5)
        report = collect(lines, _client(stub), cache_path=cache)
        assert report.videos == {}
        assert stub.count("www.youtube.com") == 0
    assert json.loads(cache.read_text(encoding="utf-8"))["search_calls"] == 1


def test_youtube_collect_refuses_more_lines_than_budget() -> None:
    stub = _Stub()
    with pytest.raises(YoutubeError, match="한도"):
        collect([(f"l{i}", "가선") for i in range(3)], _client(stub, budget=2))
    assert stub.calls == []


# --------------------------------------------------------------------- 보고서
def test_youtube_render_markdown_has_counts_queries_and_tables() -> None:
    stub = _Stub(
        search=[(200, _search_body("a1")), (500, b"{}"), (500, b"{}")],
        gemini=[(200, _gemini_body({"line-a": [{"id": "a1", "why": "현장 | 영상"}]}))],
        oembed={"a1": (200, _oembed_body("제목 | 세로줄"))},
    )
    report = collect([("line-a", "가선"), ("line-b", "나선")], _client(stub))
    text = render_markdown(report, as_of="2026-11-28")
    assert "search 호출 누계: 3회" in text
    assert "`가선 공사`" in text
    assert "https://www.youtube.com/watch?v=a1" in text
    assert "제목 / 세로줄" in text and "현장 / 영상" in text
    assert "실패" in text and "나선" in text
    assert YT_KEY not in text and GM_KEY not in text
    assert text.endswith("\n")


# ----------------------------------------------------------------------- main
def test_youtube_main_writes_json_and_markdown(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    (root / "data").mkdir(parents=True)
    (root / "research").mkdir()
    (root / "data" / "lines.json").write_text(
        json.dumps(
            {
                "lines": [
                    {"id": "line-a", "name": "가선", "sections": [{"stage": 5}]},
                    {"id": "line-b", "name": "나선", "sections": [{"stage": 3}]},
                ]
            }
        ),
        encoding="utf-8",
    )
    (root / ".env.local").write_text(f"GEMINI_API_KEY={GM_KEY}\n")
    yt_env = tmp_path / "yt.env"
    yt_env.write_text(f"YOUTUBE_API_KEY={YT_KEY}\n")
    stub = _Stub(
        search=[(200, _search_body("a1"))], gemini=[(200, _gemini_body({"line-a": ["a1"]}))]
    )
    code = main(
        ["--as-of", "2026-11-28", "--root", str(root), "--youtube-env", str(yt_env)],
        transport=stub,
    )
    assert code == 0
    out = json.loads((root / "research" / "youtube-2026-11-28.json").read_text(encoding="utf-8"))
    assert list(out) == ["line-a"]
    assert out["line-a"][0]["url"] == "https://www.youtube.com/watch?v=a1"
    md = (root / "research" / "youtube-2026-11-28.md").read_text(encoding="utf-8")
    assert "search 호출 누계: 1회" in md
    assert YT_KEY not in md and GM_KEY not in md


def test_youtube_main_reads_both_keys_from_project_env(tmp_path: Path) -> None:
    """--youtube-env 가 없으면 프로젝트의 .env.local 하나에서 두 키를 읽는다."""
    root = tmp_path / "proj"
    (root / "data").mkdir(parents=True)
    (root / "research").mkdir()
    (root / "data" / "lines.json").write_text(
        json.dumps({"lines": [{"id": "line-a", "name": "가선", "sections": [{"stage": 5}]}]}),
        encoding="utf-8",
    )
    (root / ".env.local").write_text(f"GEMINI_API_KEY={GM_KEY}\nYOUTUBE_API_KEY={YT_KEY}\n")
    stub = _Stub(
        search=[(200, _search_body("a1"))], gemini=[(200, _gemini_body({"line-a": ["a1"]}))]
    )
    assert main(["--as-of", "2026-11-28", "--root", str(root)], transport=stub) == 0


def test_youtube_main_rejects_bad_as_of(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        main(["--as-of", "20261128", "--root", str(tmp_path)], transport=_Stub())


def test_youtube_render_markdown_shows_totals_models_and_failed_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(youtube, "SELECT_BATCH_LINES", 1)  # 노선마다 한 묶음
    cache = tmp_path / "cache.json"
    lines = [("line-a", "가선"), ("line-b", "나선"), ("line-c", "다선")]
    first = _Stub(
        search=[(200, _search_body("a1")), (200, _search_body("b1")), (200, _search_body("c1"))],
        gemini=[(200, _gemini_body({"line-a": ["a1"]}))]
        + [(503, b"{}")] * 5
        + [(200, _gemini_body({"line-c": ["c1"]}))],
    )
    collect(lines, _client(first), cache_path=cache)
    second = _Stub(gemini=[(503, b"{}")] * 5)
    report = collect(lines, _client(second), cache_path=cache)
    text = render_markdown(report, as_of="2026-11-28")
    assert "search 호출 누계: 3회" in text and "이번 실행 0회" in text
    assert "Gemini 호출 누계: 12회" in text and "이번 실행 5회" in text
    assert "선별 실패 노선: 1개 — 나선" in text
    assert "가선 1 · 나선 선별 실패 · 다선 1" in text
    assert "선별 실패 — Gemini 오류: HTTP 503" in text
    assert "## 나선" not in text  # 선별 못 한 노선의 검색 결과는 싣지 않는다
    assert "watch?v=b1" not in text


def test_youtube_main_keeps_search_cache_under_research(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    (root / "data").mkdir(parents=True)
    (root / "data" / "lines.json").write_text(
        json.dumps({"lines": [{"id": "line-a", "name": "가선", "sections": [{"stage": 5}]}]}),
        encoding="utf-8",
    )
    (root / ".env.local").write_text(f"GEMINI_API_KEY={GM_KEY}\n")
    yt_env = tmp_path / "yt.env"
    yt_env.write_text(f"YOUTUBE_API_KEY={YT_KEY}\n")
    argv = ["--as-of", "2026-11-28", "--root", str(root), "--youtube-env", str(yt_env)]
    first = _Stub(search=[(200, _search_body("a1"))], gemini=[(503, b"{}")] * 5)
    assert main(argv, transport=first, sleep=lambda _: None) == 1
    cache = root / "research" / "youtube-2026-11-28-search-cache.json"
    text = cache.read_text(encoding="utf-8")
    assert YT_KEY not in text and GM_KEY not in text
    assert json.loads((root / "research" / "youtube-2026-11-28.json").read_text()) == {}
    second = _Stub(gemini=[(200, _gemini_body({"line-a": ["a1"]}))])
    assert main(argv, transport=second, sleep=lambda _: None) == 0
    assert second.count("www.googleapis.com") == 0
    out = json.loads((root / "research" / "youtube-2026-11-28.json").read_text(encoding="utf-8"))
    assert out["line-a"][0]["url"] == "https://www.youtube.com/watch?v=a1"
    md = (root / "research" / "youtube-2026-11-28.md").read_text(encoding="utf-8")
    assert "search 호출 누계: 1회" in md and "Gemini 호출 누계: 6회" in md


# ------------------------------------------------------------ curl 전송
class _FakeCurl:
    """subprocess.run 대역. 설정 파일을 읽고 응답 본문·상태를 돌려준다."""

    def __init__(self, status: int, body: bytes, returncode: int = 0) -> None:
        self.status = status
        self.body = body
        self.returncode = returncode
        self.argv: list[str] = []
        self.config = ""

    def __call__(
        self,
        argv: list[str],
        *,
        capture_output: bool,
        timeout: float,
        check: bool,
    ) -> subprocess.CompletedProcess[bytes]:
        self.argv = list(argv)
        cfg = Path(argv[argv.index("--config") + 1])
        self.config = cfg.read_text(encoding="utf-8")
        for line in self.config.splitlines():
            if line.startswith("output = "):
                out = Path(json.loads(line.split("=", 1)[1].strip()))
                out.write_bytes(self.body)
        return subprocess.CompletedProcess(argv, self.returncode, stdout=str(self.status).encode())


def test_youtube_curl_transport_keeps_keys_out_of_argv(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeCurl(200, b'{"ok": 1}')
    monkeypatch.setattr(subprocess, "run", fake)
    headers = {"x-goog-api-key": YT_KEY, "User-Agent": "ua"}
    status, body = youtube.curl_transport("https://example.test/a?b=1", headers, b'{"q":1}', 5.0)
    assert (status, body) == (200, b'{"ok": 1}')
    assert YT_KEY not in " ".join(fake.argv)
    assert YT_KEY in fake.config and "x-goog-api-key: " + YT_KEY in fake.config
    assert 'url = "https://example.test/a?b=1"' in fake.config
    assert "data-binary = " in fake.config


def test_youtube_curl_transport_returns_http_error_status(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(subprocess, "run", _FakeCurl(503, b"{}"))
    assert youtube.curl_transport("https://example.test/", {}, None, 5.0) == (503, b"{}")


def test_youtube_curl_transport_network_failure_is_transport_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(subprocess, "run", _FakeCurl(0, b"", returncode=6))
    with pytest.raises(TransportError):
        youtube.curl_transport("https://example.test/", {}, None, 5.0)
