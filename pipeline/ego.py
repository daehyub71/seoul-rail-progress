"""ego lite 브라우저로 하는 유튜브 검색·선별 (SPEC B2 v2.2, PLAN §5.3).

youtube.Client 에서 search 와 select_batch 만 바꾼다. 저장 파일·묶음·목록 밖 id 버리기·
oEmbed 확인은 youtube.collect 를 그대로 쓴다. YouTube Data API 와 Gemini API 는 부르지 않고,
실패해도 API 로 대신하지 않는다.

브라우저 스크립트(ego_search.mjs · ego_select.mjs)는 표준 입력으로 넘기고, 검색어·지시문과
결과는 임시 파일로 주고받는다. 스크립트는 제한 시간이 지나면 스스로 멈춘다(부르는 쪽을
멈춰도 브라우저 스크립트가 계속 돌기 때문이다). 로그인·사람 확인 화면이면 우회하지 않고
그 화면을 사용자에게 넘긴 뒤 멈춘다.
"""

from __future__ import annotations

import datetime
import json
import subprocess
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from pipeline.youtube import (
    MAX_PICKS,
    SEARCH_MAX_RESULTS,
    SELECT_BATCH_LINES,
    Candidate,
    Client,
    GeminiQuotaError,
    Pick,
    Transport,
    YoutubeError,
    build_batch_prompt,
    curl_transport,
    parse_batch_picks,
    search_query,
)

SEARCH_SCRIPT: Final[str] = "ego_search.mjs"
SELECT_SCRIPT: Final[str] = "ego_select.mjs"
SEARCH_LIMIT_S: Final[int] = 150
SELECT_LIMIT_S: Final[int] = 240
# 스크립트가 스스로 멈추고 작업 공간을 닫을 시간
GRACE_S: Final[int] = 60
MAX_AGE_DAYS: Final[int] = 31
GEMINI_WEB: Final[str] = "Gemini 웹 앱"
EGO_METHOD: Final[tuple[str, ...]] = (
    "검색: ego lite 브라우저로 유튜브에서 직접 — `<노선 이름> 공사` · 이번 달 · 후보 최대 "
    f"{SEARCH_MAX_RESULTS}개. 게시일은 영상 화면에서 읽고, 기준일에서 {MAX_AGE_DAYS}일이 넘은 "
    "영상은 뺀다. YouTube Data API 는 쓰지 않는다.",
    "선별: ego lite 로 연 Gemini 웹 앱(목록 안에서만 고름) — 노선 "
    f"{SELECT_BATCH_LINES}개씩 묶어 묻고, 노선당 최대 {MAX_PICKS}개. 목록 밖 id 는 버린다. "
    "실패하면 한 번 다시 해 보고, 로그인·사람 확인 화면이면 바로 멈춘다. "
    "Gemini API 는 쓰지 않는다.",
)

# (스크립트 파일 이름, 작업 내용, 제한 시간 초) -> 결과 객체
Runner = Callable[[str, Mapping[str, Any], int], dict[str, Any]]


class EgoBlockedError(GeminiQuotaError):
    """로그인·사람 확인 화면 — 다시 불러도 소용없어, 한도 초과처럼 남은 묶음도 멈춘다."""


def run_ego(script: str, job: Mapping[str, Any], limit_s: int) -> dict[str, Any]:
    """브라우저 스크립트 하나를 돌리고 결과 파일을 읽는다.

    Args:
        script: 이 폴더의 스크립트 파일 이름.
        job: 스크립트에 넘길 값.
        limit_s: 스크립트가 스스로 멈추는 시간(초).

    Returns:
        스크립트가 적은 결과 객체.

    Raises:
        YoutubeError: ego-browser 를 못 돌렸거나, 시간이 지났거나, 결과가 없을 때.
    """
    source = (Path(__file__).parent / script).read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="yt-ego-") as tmp:
        job_path = Path(tmp) / "job.json"
        out_path = Path(tmp) / "out.json"
        full = {
            **job,
            "out": str(out_path),
            "limit_ms": limit_s * 1000,
            "space": f"rail youtube {time.time_ns()}",
        }
        job_path.write_text(json.dumps(full, ensure_ascii=False), encoding="utf-8")
        try:
            done = subprocess.run(
                ["ego-browser", "nodejs"],
                input=source.replace("__JOB__", json.dumps(str(job_path)), 1),
                capture_output=True,
                text=True,
                timeout=limit_s + GRACE_S,
                check=False,
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise YoutubeError(f"ego-browser 실행 실패: {type(exc).__name__}") from exc
        try:
            result = json.loads(out_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise YoutubeError(f"ego-browser 결과가 없다 (종료 코드 {done.returncode})") from exc
    if not isinstance(result, dict):
        raise YoutubeError("ego-browser 결과가 객체가 아니다")
    return result


def utc_date(value: str) -> datetime.date | None:
    """영상 화면의 게시 시각(시간대 포함)을 UTC 날짜로 바꾼다. 읽을 수 없으면 None."""
    try:
        moment = datetime.datetime.fromisoformat(value)
    except ValueError:
        return None
    if moment.tzinfo is not None:
        moment = moment.astimezone(datetime.UTC)
    return moment.date()


class EgoClient(Client):
    """search 와 select_batch 를 ego lite 로 하는 Client. API 키를 쓰지 않는다."""

    def __init__(
        self,
        as_of: datetime.date,
        runner: Runner = run_ego,
        transport: Transport = curl_transport,
    ) -> None:
        """기준일과 브라우저 실행 함수를 받는다.

        Args:
            as_of: 기준일. 이날에서 MAX_AGE_DAYS 일이 넘게 지난 영상은 뺀다.
            runner: 브라우저 스크립트를 돌리는 함수(테스트에서는 stub).
            transport: oEmbed 요청 함수(테스트에서는 stub).
        """
        super().__init__(youtube_key="", gemini_key="", transport=transport)
        self._runner = runner
        self._oldest = as_of - datetime.timedelta(days=MAX_AGE_DAYS)

    def _run(self, script: str, job: Mapping[str, Any], limit_s: int) -> dict[str, Any]:
        result = self._runner(script, job, limit_s)
        if result.get("blocked"):
            raise EgoBlockedError(f"{result['blocked']} — 브라우저에서 직접 확인이 필요하다")
        if result.get("error"):
            raise YoutubeError(f"ego lite 실패: {result['error']}")
        return result

    def search(self, line_name: str) -> dict[str, Any]:
        """유튜브 검색 화면에서 후보를 읽어 parse_search 가 받는 모양으로 돌려준다.

        실패하면 한 번만 다시 해 본다. 로그인·사람 확인 화면이면 다시 하지 않는다.

        Raises:
            YoutubeError: 호출 상한에 닿았거나, 다시 해 봐도 실패했을 때.
        """
        job = {"query": search_query(line_name), "max": SEARCH_MAX_RESULTS}
        reason = ""
        for _ in range(2):
            if self.search_calls_before + self.search_calls >= self.search_budget:
                raise YoutubeError(f"search 호출 한도({self.search_budget}회)에 닿았다")
            self.search_calls += 1
            try:
                videos = self._run(SEARCH_SCRIPT, job, SEARCH_LIMIT_S).get("videos")
            except EgoBlockedError:
                raise
            except YoutubeError as exc:
                reason = str(exc)
                continue
            if isinstance(videos, list):
                return {"items": self._items(videos)}
            reason = "ego lite 검색 결과가 목록이 아니다"
        raise YoutubeError(reason)

    def _items(self, videos: Sequence[Any]) -> list[dict[str, Any]]:
        """브라우저가 읽은 영상을 최신순 검색 항목으로 바꾼다. 오래된 영상은 뺀다."""
        dated: list[tuple[datetime.date, dict[str, Any]]] = []
        for video in videos:
            if not isinstance(video, dict):
                continue
            day = utc_date(str(video.get("published", "")))
            if day is None or day < self._oldest:
                continue
            snippet = {
                "title": video.get("title", ""),
                "channelTitle": video.get("channel", ""),
                "publishedAt": day.isoformat(),
                "description": video.get("description", ""),
            }
            dated.append((day, {"id": {"videoId": video.get("id")}, "snippet": snippet}))
        dated.sort(key=lambda pair: pair[0], reverse=True)
        return [item for _, item in dated]

    def select_batch(
        self, items: Sequence[tuple[str, str, Sequence[Candidate]]]
    ) -> tuple[dict[str, tuple[list[Pick], int]], str]:
        """노선 묶음을 Gemini 웹 앱에서 고르게 한다. 실패하면 한 번만 다시 해 본다.

        Raises:
            EgoBlockedError: 로그인·사람 확인 화면일 때(남은 묶음도 멈춘다).
            YoutubeError: 다시 해 봐도 쓸 수 있는 답을 못 받았을 때.
        """
        job = {"prompt": build_batch_prompt(items)}
        reason = ""
        for _ in range(2):
            self.gemini_calls += 1
            try:
                text = str(self._run(SELECT_SCRIPT, job, SELECT_LIMIT_S).get("text") or "")
                # Gemini API 응답과 같은 모양으로 감싸 같은 검사를 거친다
                payload = {"candidates": [{"content": {"parts": [{"text": text}]}}]}
                return parse_batch_picks(payload, items), GEMINI_WEB
            except EgoBlockedError:
                raise
            except YoutubeError as exc:
                reason = str(exc)
        raise YoutubeError(reason)
