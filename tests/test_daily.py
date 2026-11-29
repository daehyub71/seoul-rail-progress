"""daily 테스트 — 프롬프트 조립, 유튜브 단계의 호출 방식과 하루 한 번 검색 규칙을 고정한다.

외부 호출은 모두 가짜 전송 함수로 바꾼다.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pipeline import daily, youtube

LINES_DOC: dict[str, Any] = {
    "as_of": "2026-11-28",
    "lines": [
        {
            "id": "gtx-a",
            "name": "GTX-A",
            "videos": [],
            "sections": [
                {
                    "id": "gtx-a-1",
                    "from": "수서",
                    "to": "동탄",
                    "stage": 5,
                    "target_open": "2026",
                    "as_of": "2026-11-28",
                },
                {
                    "id": "gtx-a-2",
                    "from": "동탄",
                    "to": "용인",
                    "stage": 7,
                    "target_open": "2024",
                    "as_of": "2026-11-28",
                },
            ],
        },
        {
            "id": "dongbuk",
            "name": "동북선",
            "videos": [],
            "sections": [
                {
                    "id": "dongbuk-1",
                    "from": "왕십리",
                    "to": "상계",
                    "stage": 3,
                    "target_open": "2028-08",
                    "as_of": "2026-11-28",
                },
            ],
        },
        {
            "id": "plan-only",
            "name": "구상선",
            "videos": [],
            "sections": [
                {
                    "id": "plan-only-1",
                    "from": "가",
                    "to": "나",
                    "stage": 1,
                    "target_open": "미정",
                    "as_of": "2026-11-28",
                },
            ],
        },
    ],
}

TEMPLATE = "검색 지시문"


def test_daily_news_prompt_lists_lines_with_stage_3_to_6() -> None:
    prompt = daily.news_prompt(LINES_DOC, TEMPLATE)
    assert prompt.startswith(TEMPLATE)
    assert "gtx-a — GTX-A" in prompt
    assert "dongbuk — 동북선" in prompt


def test_daily_news_prompt_excludes_lines_outside_stage_3_to_6() -> None:
    prompt = daily.news_prompt(LINES_DOC, TEMPLATE)
    assert "plan-only" not in prompt


def test_daily_monthly_prompt_lists_unopened_sections_with_fields() -> None:
    prompt = daily.monthly_prompt(LINES_DOC, TEMPLATE)
    assert prompt.startswith(TEMPLATE)
    assert "GTX-A" in prompt and "수서~동탄" in prompt
    assert "현재 단계 5" in prompt
    assert "개통 목표 2026" in prompt
    assert "기준일 2026-11-28" in prompt
    assert "구상선" in prompt  # 단계 1 구간도 목록에 든다


def test_daily_monthly_prompt_skips_opened_sections() -> None:
    prompt = daily.monthly_prompt(LINES_DOC, TEMPLATE)
    assert "동탄~용인" not in prompt


def test_daily_youtube_step_daily_cache_one_search_per_line_per_day(tmp_path: Path) -> None:
    root = tmp_path / "seoul-rail-progress"
    (root / "data").mkdir(parents=True)
    (root / "research").mkdir()
    (root / "data" / "lines.json").write_text(
        json.dumps(LINES_DOC, ensure_ascii=False), encoding="utf-8"
    )
    (root / ".env.local").write_text("GEMINI_API_KEY=test-gemini\n", encoding="utf-8")
    env_dir = tmp_path / "utube-trend-tracer"
    env_dir.mkdir()
    (env_dir / ".env").write_text("YOUTUBE_API_KEY=test-youtube\n", encoding="utf-8")

    searches: list[str] = []

    def fake(
        url: str, headers: Mapping[str, str], data: bytes | None, timeout: float
    ) -> tuple[int, bytes]:
        if url.startswith(youtube.SEARCH_ENDPOINT):
            searches.append(url)
            payload: dict[str, Any] = {
                "items": [
                    {
                        "id": {"videoId": "abc123"},
                        "snippet": {
                            "publishedAt": "2026-11-01T00:00:00Z",
                            "title": "GTX-A 공사 현장",
                            "channelTitle": "채널",
                            "description": "설명",
                        },
                    }
                ]
            }
            return 200, json.dumps(payload).encode("utf-8")
        if url.startswith(youtube.GEMINI_ENDPOINT):
            text = json.dumps({"gtx-a": [{"id": "abc123", "why": "공사 현장"}]}, ensure_ascii=False)
            gemini: dict[str, Any] = {"candidates": [{"content": {"parts": [{"text": text}]}}]}
            return 200, json.dumps(gemini).encode("utf-8")
        if url.startswith(youtube.OEMBED_ENDPOINT):
            return 200, json.dumps({"title": "GTX-A 공사 현장", "author_name": "채널"}).encode()
        raise AssertionError(f"뜻밖의 요청: {url}")

    def no_sleep(seconds: float) -> None:
        return None

    first = daily.youtube_step("2026-11-28", root, transport=fake, sleep=no_sleep)
    second = daily.youtube_step("2026-11-28", root, transport=fake, sleep=no_sleep)
    assert first == 0 and second == 0
    # 같은 날 두 번 돌려도 단계 5·6 노선(GTX-A 하나)의 검색은 한 번뿐이다
    assert len(searches) == 1
    cache = root / "research" / "youtube-2026-11-28-search-cache.json"
    assert cache.exists()
    assert (root / "research" / "youtube-2026-11-28.json").exists()


def test_daily_youtube_step_returns_nonzero_when_a_line_fails(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    (root / "data").mkdir(parents=True)
    (root / "data" / "lines.json").write_text(json.dumps(LINES_DOC), encoding="utf-8")
    (root / ".env.local").write_text("GEMINI_API_KEY=test-gemini\n", encoding="utf-8")
    (tmp_path / "utube-trend-tracer").mkdir()
    (tmp_path / "utube-trend-tracer" / ".env").write_text(
        "YOUTUBE_API_KEY=test-youtube\n", encoding="utf-8"
    )

    def refuse(
        url: str, headers: Mapping[str, str], data: bytes | None, timeout: float
    ) -> tuple[int, bytes]:
        return 403, b'{"error": {"message": "quota"}}'

    assert daily.youtube_step("2026-11-28", root, transport=refuse, sleep=lambda s: None) == 1


def test_daily_cli_prompt_news_prints_template_and_lines(
    tmp_path: Path,
    capsys: Any,  # noqa: ANN401 — pytest capsys
) -> None:
    root = tmp_path / "proj"
    (root / "data").mkdir(parents=True)
    (root / "research").mkdir()
    (root / "data" / "lines.json").write_text(json.dumps(LINES_DOC), encoding="utf-8")
    (root / "research" / "prompt-daily-news.txt").write_text(TEMPLATE, encoding="utf-8")
    assert daily.main(["--root", str(root), "prompt-news"]) == 0
    out = capsys.readouterr().out
    assert TEMPLATE in out and "gtx-a — GTX-A" in out


def _v(video_id: str) -> dict[str, str]:
    return {
        "title": f"영상 {video_id}",
        "channel": "채널",
        "url": f"https://www.youtube.com/watch?v={video_id}",
        "published": "2026-11-01",
    }


def test_daily_merge_videos_new_first_then_existing_order() -> None:
    latest = {"gtx-a": [_v("old1"), _v("old2")]}
    today = {"gtx-a": [_v("new1")]}
    merged = daily.merge_videos(latest, today)
    assert [v["url"] for v in merged["gtx-a"]] == [
        _v("new1")["url"],
        _v("old1")["url"],
        _v("old2")["url"],
    ]


def test_daily_merge_videos_dedupes_by_url() -> None:
    latest = {"gtx-a": [_v("same"), _v("old")]}
    today = {"gtx-a": [_v("same")]}
    merged = daily.merge_videos(latest, today)
    assert [v["url"] for v in merged["gtx-a"]] == [_v("same")["url"], _v("old")["url"]]


def test_daily_merge_videos_caps_per_line_and_keeps_absent_lines() -> None:
    latest = {"gtx-a": [_v(f"o{i}") for i in range(4)], "dongbuk": [_v("d1")]}
    today = {"gtx-a": [_v(f"n{i}") for i in range(3)]}
    merged = daily.merge_videos(latest, today, per_line=5)
    assert len(merged["gtx-a"]) == 5
    assert merged["dongbuk"] == [_v("d1")]


def test_daily_merge_videos_same_day_is_identity() -> None:
    latest = {"gtx-a": [_v("a"), _v("b")]}
    assert daily.merge_videos(latest, latest) == latest


def test_daily_merge_videos_rejects_wrong_shape() -> None:
    import pytest

    with pytest.raises(ValueError):
        daily.merge_videos({"gtx-a": {"url": "x"}}, {})  # type: ignore[dict-item]


def _seed_root(tmp_path: Path, as_of_videos: dict[str, Any] | None) -> Path:
    root = tmp_path / "proj"
    (root / "data").mkdir(parents=True)
    (root / "research").mkdir()
    (root / "data" / "lines.json").write_text(json.dumps(LINES_DOC), encoding="utf-8")
    if as_of_videos is not None:
        (root / "research" / "youtube-2026-11-28.json").write_text(
            json.dumps(as_of_videos), encoding="utf-8"
        )
    return root


def test_daily_merge_videos_cli_seeds_latest_from_as_of_file(tmp_path: Path) -> None:
    root = _seed_root(tmp_path, {"gtx-a": [_v("a")]})
    assert daily.main(["--root", str(root), "merge-videos", "--today", "2026-11-28"]) == 0
    latest = json.loads((root / "research" / "youtube-latest.json").read_text(encoding="utf-8"))
    assert latest == {"gtx-a": [_v("a")]}


def test_daily_merge_videos_cli_accumulates_today_file(tmp_path: Path) -> None:
    root = _seed_root(tmp_path, {"gtx-a": [_v("a")]})
    (root / "research" / "youtube-2026-11-29.json").write_text(
        json.dumps({"gtx-a": [_v("b")]}), encoding="utf-8"
    )
    daily.main(["--root", str(root), "merge-videos", "--today", "2026-11-29"])
    latest = json.loads((root / "research" / "youtube-latest.json").read_text(encoding="utf-8"))
    assert [v["url"] for v in latest["gtx-a"]] == [_v("b")["url"], _v("a")["url"]]


def test_daily_merge_videos_cli_writes_only_when_changed(tmp_path: Path) -> None:
    root = _seed_root(tmp_path, {"gtx-a": [_v("a")]})
    daily.main(["--root", str(root), "merge-videos", "--today", "2026-11-28"])
    latest_path = root / "research" / "youtube-latest.json"
    before = latest_path.stat().st_mtime_ns
    daily.main(["--root", str(root), "merge-videos", "--today", "2026-11-28"])
    assert latest_path.stat().st_mtime_ns == before


def test_daily_merge_videos_cli_works_without_today_file(tmp_path: Path) -> None:
    root = _seed_root(tmp_path, {"gtx-a": [_v("a")]})
    assert daily.main(["--root", str(root), "merge-videos", "--today", "2026-12-01"]) == 0
    assert (root / "research" / "youtube-latest.json").exists()
