"""매일·매월 자동 갱신의 조립 도구 — scripts/daily_update.sh · monthly_leads.sh 가 쓴다.

    venv/bin/python -m pipeline.daily youtube --today 2026-11-28
    venv/bin/python -m pipeline.daily prompt-news
    venv/bin/python -m pipeline.daily prompt-monthly

- youtube: ego lite 로 유튜브 검색(노선당 1회·날짜별 캐시) → Gemini 웹 앱 선별 → oEmbed
  (pipeline.ego). API 키를 쓰지 않는다.
  단계 5·6 노선만 대상이다. 결과는 research/youtube-<기준일>.json.
- prompt-news: 최근 7일 소식 검색 지시문 + 단계 3~6 노선 목록.
- prompt-monthly: 개통 전 구간(단계 1~6) 목록을 붙인 월간 단서 지시문.

이 도구는 API 키를 읽지 않는다.
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from pipeline import ego, youtube
from pipeline.export import write_text_stable
from pipeline.youtube import Transport, curl_transport

ROOT: Final[Path] = Path(__file__).resolve().parents[1]
NEWS_STAGES: Final[frozenset[int]] = frozenset({3, 4, 5, 6})
MONTHLY_STAGES: Final[frozenset[int]] = frozenset({1, 2, 3, 4, 5, 6})
NEWS_TEMPLATE: Final[str] = "research/prompt-daily-news.txt"
MONTHLY_TEMPLATE: Final[str] = "research/prompt-monthly-leads.txt"
# 노선별 영상 누적 파일 — build_lines 가 --youtube-date latest 로 읽는다
LATEST_VIDEOS: Final[str] = "research/youtube-latest.json"
VIDEOS_PER_LINE: Final[int] = 6


def _stages(line: Mapping[str, Any]) -> set[int]:
    """노선 안 구간들의 단계 집합."""
    return {int(s.get("stage", 0)) for s in line.get("sections", [])}


def news_prompt(lines_doc: Mapping[str, Any], template: str) -> str:
    """소식 검색 지시문. 단계 3~6 구간이 있는 노선 목록을 끝에 붙인다.

    Args:
        lines_doc: lines.json 문서.
        template: research/prompt-daily-news.txt 내용.

    Returns:
        완성된 지시문.
    """
    rows = [
        f"{line['id']} — {line['name']}"
        for line in lines_doc.get("lines", [])
        if _stages(line) & NEWS_STAGES
    ]
    return template.rstrip() + "\n\n[노선 목록: line_id — 노선 이름]\n" + "\n".join(rows) + "\n"


def monthly_prompt(lines_doc: Mapping[str, Any], template: str) -> str:
    """월간 단서 지시문. 개통 전 구간(단계 1~6)을 하나씩 붙인다.

    Args:
        lines_doc: lines.json 문서.
        template: research/prompt-monthly-leads.txt 내용.

    Returns:
        완성된 지시문.
    """
    rows: list[str] = []
    for line in lines_doc.get("lines", []):
        for section in line.get("sections", []):
            stage = int(section.get("stage", 0))
            if stage not in MONTHLY_STAGES:
                continue
            rows.append(
                f"- {line['name']} ({line['id']}/{section['id']}) · "
                f"{section['from']}~{section['to']} · 현재 단계 {stage} · "
                f"개통 목표 {section['target_open']} · 기준일 {section['as_of']}"
            )
    return template.rstrip() + "\n\n[구간 목록]\n" + "\n".join(rows) + "\n"


def youtube_step(
    today: str,
    root: Path,
    transport: Transport = curl_transport,
    runner: ego.Runner = ego.run_ego,
) -> int:
    """공사 중 노선의 영상을 ego lite 로 모은다 (SPEC B2 v2.2). API 키를 쓰지 않는다.

    검색 결과는 research/youtube-<기준일>-search-cache.json 에 쌓여, 같은 날 다시 돌려도
    노선당 검색은 한 번만 한다.

    Args:
        today: 기준일 YYYY-MM-DD.
        root: 프로젝트 루트.
        transport: oEmbed 요청 함수(테스트에서는 가짜).
        runner: 브라우저 실행 함수(테스트에서는 가짜).

    Returns:
        종료 코드 — 실패한 노선이 있거나 중단했으면 1.
    """
    research = root / "research"
    client = ego.EgoClient(datetime.date.fromisoformat(today), runner=runner, transport=transport)
    try:
        report = youtube.collect(
            youtube.construction_lines(_load_lines(root)),
            client,
            cache_path=research / f"youtube-{today}-search-cache.json",
        )
    except youtube.YoutubeError as exc:
        print(f"중단: {exc}", file=sys.stderr)
        return 1
    return youtube.write_report(report, research, today, ego.EGO_METHOD)


def _video_key(video: Mapping[str, Any]) -> str:
    """영상 중복 판정 키 — 주소, 없으면 제목."""
    return str(video.get("url") or video.get("title") or "")


def _as_video_lists(doc: Any, where: str) -> dict[str, list[dict[str, Any]]]:  # noqa: ANN401
    """{노선 id: [영상]} 모양인지 확인하고 복사해 돌려준다. 아니면 ValueError."""
    if not isinstance(doc, dict):
        raise ValueError(f"영상 파일은 객체여야 한다: {where}")
    out: dict[str, list[dict[str, Any]]] = {}
    for line_id, videos in doc.items():
        if not isinstance(videos, list) or not all(isinstance(v, dict) for v in videos):
            raise ValueError(f"노선 {line_id} 의 영상은 객체 목록이어야 한다: {where}")
        out[str(line_id)] = [dict(v) for v in videos]
    return out


def merge_videos(
    latest: Mapping[str, Sequence[Mapping[str, Any]]],
    today: Mapping[str, Sequence[Mapping[str, Any]]],
    per_line: int = VIDEOS_PER_LINE,
) -> dict[str, list[dict[str, Any]]]:
    """누적 영상 목록에 오늘 찾은 영상을 합친다. 순수 함수.

    노선마다 오늘 새로 찾은 영상(누적에 없던 것)을 앞에 두고, 기존 목록 순서를 잇는다.
    같은 주소는 한 번만 싣고, 노선당 per_line 건까지만 둔다. 오늘 파일에 없는 노선은
    기존 영상을 그대로 둔다.

    Args:
        latest: 누적 파일 내용 {노선 id: [영상]}.
        today: 오늘 파일 내용 {노선 id: [영상]}.
        per_line: 노선당 최대 건수.

    Returns:
        합친 {노선 id: [영상]}.

    Raises:
        ValueError: 모양이 {노선 id: [객체]} 가 아닐 때.
    """
    base = _as_video_lists(latest, "latest")
    fresh = _as_video_lists(today, "today")
    out: dict[str, list[dict[str, Any]]] = {}
    for line_id in [*base, *(k for k in fresh if k not in base)]:
        existing = base.get(line_id, [])
        existing_keys = {_video_key(v) for v in existing}
        ordered = [v for v in fresh.get(line_id, []) if _video_key(v) not in existing_keys]
        ordered += existing
        seen: set[str] = set()
        kept: list[dict[str, Any]] = []
        for video in ordered:
            key = _video_key(video)
            if key in seen:
                continue
            seen.add(key)
            kept.append(video)
        out[line_id] = kept[:per_line]
    return out


def _read_videos(path: Path) -> dict[str, list[dict[str, Any]]]:
    """영상 파일을 읽는다."""
    return _as_video_lists(json.loads(path.read_text(encoding="utf-8")), path.name)


def merge_videos_file(root: Path, today: str) -> str:
    """research/youtube-latest.json 을 오늘 파일로 갱신한다.

    누적 파일이 없으면 data/lines.json 의 기준일 파일로 만든다. 내용이 바뀌었거나 파일이
    없을 때만 쓴다.

    Args:
        root: 프로젝트 루트.
        today: 기준일 YYYY-MM-DD.

    Returns:
        한 줄 요약.
    """
    research = root / "research"
    latest_path = root / LATEST_VIDEOS
    if latest_path.exists():
        latest = _read_videos(latest_path)
    else:
        as_of = str(_load_lines(root)["as_of"])
        seed = research / f"youtube-{as_of}.json"
        latest = _read_videos(seed) if seed.exists() else {}
    today_path = research / f"youtube-{today}.json"
    fresh = _read_videos(today_path) if today_path.exists() else {}
    merged = merge_videos(latest, fresh)
    text = json.dumps(merged, ensure_ascii=False, indent=2) + "\n"
    changed = not latest_path.exists() or latest_path.read_text(encoding="utf-8") != text
    if changed:
        write_text_stable(latest_path, text)
    state = "갱신" if changed else "변화 없음"
    return (
        f"youtube-latest {state} · 노선 {len(merged)}개 · 오늘 파일 {'있음' if fresh else '없음'}"
    )


def _load_lines(root: Path) -> dict[str, Any]:
    """lines.json 을 읽는다."""
    loaded = json.loads((root / "data" / "lines.json").read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ValueError("lines.json 최상위가 객체가 아니다")
    return loaded


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="pipeline.daily", description="자동 갱신 도구 모음.")
    parser.add_argument("--root", type=Path, default=ROOT, help="프로젝트 루트")
    sub = parser.add_subparsers(dest="command", required=True)
    yt = sub.add_parser("youtube", help="단계 5·6 노선의 유튜브 영상 수집")
    yt.add_argument("--today", required=True, help="기준일 YYYY-MM-DD")
    mv = sub.add_parser(
        "merge-videos", help="오늘 영상을 누적 파일 research/youtube-latest.json 에 합친다"
    )
    mv.add_argument("--today", required=True, help="기준일 YYYY-MM-DD")
    sub.add_parser("prompt-news", help="소식 검색 지시문을 출력")
    sub.add_parser("prompt-monthly", help="월간 단서 지시문을 출력")
    args = parser.parse_args(argv)
    if args.command in ("youtube", "merge-videos"):
        try:
            datetime.date.fromisoformat(args.today)
        except ValueError:
            parser.error(f"--today 는 YYYY-MM-DD 여야 한다: {args.today!r}")
    return args


def main(argv: Sequence[str] | None = None) -> int:
    """명령줄 진입점.

    Args:
        argv: 인자 목록. None 이면 sys.argv.

    Returns:
        종료 코드.
    """
    args = _parse_args(argv)
    root: Path = args.root
    if args.command == "youtube":
        return youtube_step(args.today, root)
    if args.command == "merge-videos":
        print(merge_videos_file(root, args.today))
        return 0
    lines_doc = _load_lines(root)
    if args.command == "prompt-news":
        template = (root / NEWS_TEMPLATE).read_text(encoding="utf-8")
        print(news_prompt(lines_doc, template))
    else:
        template = (root / MONTHLY_TEMPLATE).read_text(encoding="utf-8")
        print(monthly_prompt(lines_doc, template))
    return 0


if __name__ == "__main__":
    sys.exit(main())
