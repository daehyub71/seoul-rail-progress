"""공사 중 노선의 유튜브 영상 모으기 (TASKS T2-5, SPEC v1.4·v1.5).

    venv/bin/python -m pipeline.youtube --as-of 2026-11-28

흐름: 검색(YouTube Data API v3 search, 노선당 1회) → 선별(Gemini, 노선 10개씩 한 묶음,
검색 도구 없이 목록 안에서만) → 실재 확인(oEmbed). 목록 밖 id 와 실재하지 않는 영상은 버린다.

입력 (읽기만 한다):
    data/lines.json                 — 단계 5·6 구간이 있는 노선만 대상
    ../utube-trend-tracer/.env      — YOUTUBE_API_KEY (다른 운영 프로젝트와 하루 한도를 같이 쓴다)
    .env.local                      — GEMINI_API_KEY

산출물:
    research/youtube-<기준일>.json   — {"<노선 id>": [{title, channel, url, published}]}
    research/youtube-<기준일>.md     — 노선별 표, 검색어, 호출 횟수(누계)
    research/youtube-<기준일>-search-cache.json — 검색 결과·선별 결과·호출 누계

키는 요청 헤더(x-goog-api-key)로만 보내고 주소·오류 문구·산출물에 남기지 않는다.
검색 결과는 받자마자 저장 파일에 적는다 — 선별이 실패해도 다시 실행할 때 search 를
부르지 않는다. search 가 실패하면 한 번만 다시 해 보고 멈춘다. 선별(Gemini)은 노선 10개를
한 번에 묶어 부른다. 503·연결 실패·한도 문구가 없는 429 는 20·40·80초 뒤 다시 해 보고,
그래도 안 되면 모델을 한 번 바꿔 본다. 한도 초과 429("quota")는 기다리지도 다시 하지도 않고
모델만 한 번 바꿔 보며, 그것도 한도면 남은 묶음은 부르지 않는다. 선별하지 못한 노선은
"선별 실패"로 남기고 검색 결과를 선별 없이 싣지 않는다.
영상 제목의 주장은 영상의 주장일 뿐이고, 이 모듈은 lines.json 의 단계·개통 목표를
건드리지 않는다.
"""

from __future__ import annotations

import argparse
import datetime
import html
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Final

from pipeline.export import write_text_stable

SEARCH_ENDPOINT: Final[str] = "https://www.googleapis.com/youtube/v3/search"
GEMINI_ENDPOINT: Final[str] = "https://generativelanguage.googleapis.com/v1beta/models"
OEMBED_ENDPOINT: Final[str] = "https://www.youtube.com/oembed"
GEMINI_MODEL: Final[str] = "gemini-3.8-flash"
# 다시 해 봐도 안 될 때 한 번만 바꿔 보는 모델
GEMINI_FALLBACK_MODEL: Final[str] = "gemini-flash-latest"
# 503·429 를 받았을 때 다시 해 보기 전에 기다리는 시간(초)
GEMINI_RETRY_DELAYS_S: Final[tuple[float, ...]] = (20.0, 40.0, 80.0)
_GEMINI_RETRY_STATUSES: Final[frozenset[int]] = frozenset({429, 503})
# 일반 이름만 쓴다 (개인정보·연락처 금지)
USER_AGENT: Final[str] = "rail-map-pipeline/0.1"
# search 호출 상한 — 유튜브 키의 하루 한도를 다른 프로젝트와 같이 쓴다
SEARCH_BUDGET: Final[int] = 30
SEARCH_MAX_RESULTS: Final[int] = 15
PUBLISHED_AFTER: Final[str] = "2025-12-01"
# 노선당 싣는 영상 수 상한
MAX_PICKS: Final[int] = 5
# 한 번의 Gemini 호출에 넣는 노선 수
SELECT_BATCH_LINES: Final[int] = 10
# 공사 중 등급에 드는 단계 (SPEC §1.1)
CONSTRUCTION_STAGES: Final[frozenset[int]] = frozenset({5, 6})
_STOPPED: Final[str] = "앞 노선에서 멈춰 시도하지 않음"
_SELECT_FAILED: Final[str] = "선별 실패"

Transport = Callable[[str, Mapping[str, str], bytes | None, float], tuple[int, bytes]]


class YoutubeError(RuntimeError):
    """수집을 이어 갈 수 없다 (한도·오류 응답·쓸 수 없는 답)."""


class TransportError(RuntimeError):
    """응답을 받지 못했다 (연결·시간 초과)."""


class GeminiQuotaError(YoutubeError):
    """Gemini 하루 한도 초과(429 quota). 대체 모델도 한도면 이 예외로 멈춘다."""


class _SelectAttemptError(Exception):
    """Gemini 호출 한 번이 실패했다.

    Attributes:
        reason: 실패 사유(키 값 제거).
        retryable: 기다린 뒤 다시 해 볼 만하면 참.
        quota: 한도 초과 429 이면 참 (기다려도 소용없다).
    """

    def __init__(self, reason: str, retryable: bool, quota: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.retryable = retryable
        self.quota = quota


@dataclass(frozen=True)
class Candidate:
    """검색 결과 한 줄.

    Attributes:
        id: 영상 id.
        title: 제목.
        channel: 채널 이름.
        published: 게시일 YYYY-MM-DD.
        description: 설명 앞부분.
    """

    id: str
    title: str
    channel: str
    published: str
    description: str


@dataclass(frozen=True)
class Pick:
    """Gemini 가 고른 영상.

    Attributes:
        id: 영상 id (검색 목록 안에 있는 것만).
        why: 고른 이유 한 줄.
    """

    id: str
    why: str


@dataclass
class LineResult:
    """노선 하나의 수집 결과.

    Attributes:
        line_id: 노선 id.
        name: 노선 이름.
        query: 검색어.
        candidates: 검색 결과 수.
        picks: 실재 확인까지 통과한 영상과 고른 이유.
        outside_list: Gemini 가 목록 밖 id 를 고른 수(버림).
        not_found: 실재 확인에 실패해 뺀 수.
        error: 실패 사유. 성공이면 None.
        model: 선별에 쓴 Gemini 모델. 선별하지 않았으면 빈 문자열.
    """

    line_id: str
    name: str
    query: str
    candidates: int = 0
    picks: list[tuple[dict[str, str], str]] = field(default_factory=list)
    outside_list: int = 0
    not_found: int = 0
    error: str | None = None
    model: str = ""


@dataclass
class Report:
    """수집 전체 결과.

    Attributes:
        lines: 노선별 결과(입력 순서).
        search_calls: 이번 실행의 search 호출 횟수(다시 해 본 것 포함).
        gemini_calls: 이번 실행의 Gemini 호출 횟수.
        oembed_calls: 이번 실행의 oEmbed 호출 횟수.
        cached: 저장해 둔 검색 결과를 써서 search 를 부르지 않은 노선 id.
        total_search_calls: 앞선 실행을 더한 search 호출 누계.
        total_gemini_calls: 앞선 실행을 더한 Gemini 호출 누계.
    """

    lines: list[LineResult] = field(default_factory=list)
    search_calls: int = 0
    gemini_calls: int = 0
    oembed_calls: int = 0
    cached: list[str] = field(default_factory=list)
    total_search_calls: int = 0
    total_gemini_calls: int = 0

    @property
    def videos(self) -> dict[str, list[dict[str, str]]]:
        """성공한 노선의 영상 목록 — youtube-<기준일>.json 의 내용."""
        return {r.line_id: [v for v, _ in r.picks] for r in self.lines if r.error is None}

    @property
    def failed(self) -> list[str]:
        """실패했거나 시도하지 못한 노선 id."""
        return [r.line_id for r in self.lines if r.error is not None]

    @property
    def select_failed(self) -> list[LineResult]:
        """검색은 했지만 선별하지 못한 노선."""
        return [r for r in self.lines if r.error is not None and r.error.startswith(_SELECT_FAILED)]


def read_env_key(path: Path, key: str) -> str:
    """env 파일에서 키 하나를 읽는다. 값은 어디에도 적지 않는다.

    Args:
        path: env 파일 경로.
        key: 변수 이름.

    Returns:
        변수 값(따옴표 제거).

    Raises:
        YoutubeError: 파일이 없거나 변수가 없을 때. 문구에 파일 내용은 넣지 않는다.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise YoutubeError(f"env 파일을 읽을 수 없다: {path}") from exc
    for raw in text.splitlines():
        line = raw.strip().removeprefix("export ").strip()
        name, sep, value = line.partition("=")
        if sep and name.strip() == key:
            value = value.strip().strip("\"'")
            if value:
                return value
    raise YoutubeError(f"{key} 가 없다: {path}")


def construction_lines(doc: Mapping[str, Any]) -> list[tuple[str, str]]:
    """공사 중(단계 5·6) 구간이 하나라도 있는 노선을 고른다.

    Args:
        doc: lines.json 문서.

    Returns:
        (노선 id, 노선 이름) 목록 — 문서 순서.
    """
    out: list[tuple[str, str]] = []
    for line in doc.get("lines", []):
        stages = {section.get("stage") for section in line.get("sections", [])}
        if stages & CONSTRUCTION_STAGES:
            out.append((str(line["id"]), str(line["name"])))
    return out


def search_query(line_name: str) -> str:
    """노선의 검색어를 만든다."""
    return f"{line_name} 공사"


def search_url(line_name: str) -> str:
    """search 요청 주소를 만든다. 키는 넣지 않는다(헤더로 보낸다).

    Args:
        line_name: 노선 이름.

    Returns:
        요청 주소.
    """
    params = {
        "part": "snippet",
        "q": search_query(line_name),
        "type": "video",
        "maxResults": str(SEARCH_MAX_RESULTS),
        "order": "date",
        "publishedAfter": f"{PUBLISHED_AFTER}T00:00:00Z",
        "regionCode": "KR",
        "relevanceLanguage": "ko",
    }
    return f"{SEARCH_ENDPOINT}?{urllib.parse.urlencode(params)}"


def parse_search(payload: Mapping[str, Any]) -> list[Candidate]:
    """search 응답에서 영상 후보를 뽑는다.

    영상이 아닌 항목, 같은 id 의 중복, 기준일보다 앞선 영상은 뺀다.
    제목·채널의 HTML 문자 참조는 푼다.

    Args:
        payload: search 응답.

    Returns:
        후보 목록 — 응답 순서(최신순).
    """
    out: list[Candidate] = []
    seen: set[str] = set()
    for item in payload.get("items", []):
        ident = item.get("id")
        video_id = ident.get("videoId") if isinstance(ident, dict) else None
        snippet = item.get("snippet")
        if not isinstance(video_id, str) or not video_id or not isinstance(snippet, dict):
            continue
        published = str(snippet.get("publishedAt", ""))[:10]
        if video_id in seen or published < PUBLISHED_AFTER:
            continue
        seen.add(video_id)
        out.append(
            Candidate(
                id=video_id,
                title=html.unescape(str(snippet.get("title", ""))).strip(),
                channel=html.unescape(str(snippet.get("channelTitle", ""))).strip(),
                published=published,
                description=html.unescape(str(snippet.get("description", "")))[:200],
            )
        )
    return out


def build_batch_prompt(items: Sequence[tuple[str, str, Sequence[Candidate]]]) -> str:
    """Gemini 에 보낼 묶음 선별 지시문을 만든다.

    Args:
        items: (노선 id, 노선 이름, 검색 후보) 목록.

    Returns:
        지시문(노선별 후보 목록 JSON 포함).
    """
    listing = [
        {
            "line_id": line_id,
            "line": name,
            "videos": [
                {
                    "id": c.id,
                    "title": c.title,
                    "channel": c.channel,
                    "published": c.published,
                    "desc": c.description,
                }
                for c in candidates
            ],
        }
        for line_id, name, candidates in items
    ]
    return (
        "아래는 노선별 유튜브 검색 결과(JSON)다. 각 노선('line')마다 그 노선의 공사 현장·진행 "
        f"상황·개통 일정을 실제로 다루는 영상만 노선당 최대 {MAX_PICKS}개 골라라. "
        "부동산 분양 홍보, 다른 노선이 주제인 영상, 낚시성 제목은 뺀다. "
        "맞는 영상이 없으면 빈 배열을 내라. 목록에 없는 영상을 만들지 마라. "
        "입력의 모든 line_id 를 키로 넣어라. "
        "JSON 객체 하나만 출력: "
        '{"<line_id>": [{"id": "...", "why": "한 줄 — 제목·설명에서 읽히는 내용만"}], ...}\n'
        + json.dumps(listing, ensure_ascii=False)
    )


_FENCE_RE = re.compile(r"^```[a-zA-Z]*\s*|\s*```$")


def _gemini_json(payload: Mapping[str, Any]) -> object:
    """generateContent 응답 본문에서 JSON 값을 꺼낸다 (코드펜스 제거).

    Raises:
        YoutubeError: 본문이 없거나 JSON 이 아닐 때.
    """
    try:
        parts = payload["candidates"][0]["content"]["parts"]
        text = "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict))
    except (KeyError, IndexError, TypeError) as exc:
        raise YoutubeError("Gemini 응답에 본문이 없다") from exc
    try:
        return json.loads(_FENCE_RE.sub("", text.strip()))
    except ValueError as exc:
        raise YoutubeError("Gemini 답이 JSON 이 아니다") from exc


def parse_batch_picks(
    payload: Mapping[str, Any], items: Sequence[tuple[str, str, Sequence[Candidate]]]
) -> dict[str, tuple[list[Pick], int]]:
    """묶음 선별 응답에서 노선별 고른 영상을 뽑는다. 목록 밖 id 는 버린다.

    응답에 키가 없거나 값이 배열이 아닌 노선은 결과에 넣지 않는다(선별 실패로 본다).
    입력에 없는 키는 무시한다.

    Args:
        payload: generateContent 응답.
        items: 요청한 (노선 id, 노선 이름, 검색 후보) 목록. 각 노선의 후보 안의 id 만 인정한다.

    Returns:
        {노선 id: (고른 영상 — 최대 MAX_PICKS 개, 목록 밖 id 를 고른 수)}.

    Raises:
        YoutubeError: 응답에 본문이 없거나, JSON 이 아니거나, 최상위가 객체가 아닐 때.
    """
    raw = _gemini_json(payload)
    if not isinstance(raw, dict):
        raise YoutubeError("Gemini 답이 객체가 아니다")
    out: dict[str, tuple[list[Pick], int]] = {}
    for line_id, _name, candidates in items:
        entries = raw.get(line_id)
        if not isinstance(entries, list):
            continue
        known = {c.id for c in candidates}
        kept: list[Pick] = []
        seen: set[str] = set()
        dropped = 0
        for entry in entries:
            video_id = entry.get("id") if isinstance(entry, dict) else entry
            why = str(entry.get("why") or "") if isinstance(entry, dict) else ""
            if not isinstance(video_id, str) or video_id not in known:
                dropped += 1
                continue
            if video_id in seen:
                continue
            seen.add(video_id)
            if len(kept) < MAX_PICKS:
                kept.append(Pick(video_id, why.strip()[:200]))
        out[line_id] = (kept, dropped)
    return out


def watch_url(video_id: str) -> str:
    """영상 시청 주소."""
    return f"https://www.youtube.com/watch?v={video_id}"


def _curl_quote(text: str) -> str:
    """curl 설정 파일의 큰따옴표 문자열로 감싼다."""
    escaped = (
        text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r")
    )
    return f'"{escaped}"'


def curl_transport(
    url: str, headers: Mapping[str, str], data: bytes | None, timeout_s: float
) -> tuple[int, bytes]:
    """curl(subprocess)로 요청을 보낸다. HTTP 오류 상태도 (상태, 본문)으로 돌려준다.

    이 맥의 파이썬 urllib 은 인증서 오류가 나서 curl 을 쓴다. 헤더(키 포함)와 본문은
    명령줄 인자에 넣지 않고 0700 임시 폴더의 설정 파일로 넘기며, 끝나면 지운다.

    Args:
        url: 요청 주소.
        headers: 요청 헤더.
        data: 본문. None 이면 GET.
        timeout_s: 제한 시간(초).

    Returns:
        (HTTP 상태, 본문).

    Raises:
        TransportError: 연결 실패·시간 초과. 문구에 주소·헤더는 넣지 않는다.
    """
    with tempfile.TemporaryDirectory(prefix="yt-curl-") as tmp:
        base = Path(tmp)
        out_path = base / "body.bin"
        lines = [
            f"url = {_curl_quote(url)}",
            "silent",
            f"max-time = {timeout_s:g}",
            f"output = {_curl_quote(str(out_path))}",
            'write-out = "%{http_code}"',
        ]
        for name, value in headers.items():
            lines.append(f"header = {_curl_quote(f'{name}: {value}')}")
        if data is not None:
            body_path = base / "request.bin"
            body_path.write_bytes(data)
            lines.append(f"data-binary = {_curl_quote('@' + str(body_path))}")
        cfg_path = base / "curl.cfg"
        cfg_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        try:
            done = subprocess.run(
                ["curl", "--config", str(cfg_path)],
                capture_output=True,
                timeout=timeout_s + 10,
                check=False,
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise TransportError(type(exc).__name__) from exc
        if done.returncode != 0:
            raise TransportError(f"curl 종료 코드 {done.returncode}")
        try:
            status = int(done.stdout.decode("ascii").strip())
        except ValueError as exc:
            raise TransportError("curl 상태 코드를 읽지 못했다") from exc
        body = out_path.read_bytes() if out_path.exists() else b""
        return status, body


class Client:
    """세 가지 외부 호출(search · Gemini · oEmbed)과 호출 횟수.

    Attributes:
        search_calls: search 호출 횟수(다시 해 본 것 포함).
        gemini_calls: Gemini 호출 횟수.
        oembed_calls: oEmbed 호출 횟수.
        search_budget: search 호출 상한(앞선 실행을 더한 누계 기준).
        search_calls_before: 앞선 실행에서 이미 쓴 search 호출 수.
    """

    def __init__(
        self,
        youtube_key: str,
        gemini_key: str,
        transport: Transport = curl_transport,
        search_budget: int = SEARCH_BUDGET,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """키와 전송 함수를 받는다.

        Args:
            youtube_key: YouTube Data API 키.
            gemini_key: Gemini API 키.
            transport: 요청을 보내는 함수(테스트에서는 stub).
            search_budget: search 호출 상한.
            sleep: 다시 해 보기 전에 기다리는 함수(테스트에서는 stub).
        """
        self._youtube_key = youtube_key
        self._gemini_key = gemini_key
        self._transport = transport
        self._sleep = sleep
        self.search_budget = search_budget
        self.search_calls_before = 0
        self.search_calls = 0
        self.gemini_calls = 0
        self.oembed_calls = 0

    def _scrub(self, text: str) -> str:
        """문구에서 키 값을 지운다."""
        for secret in (self._youtube_key, self._gemini_key):
            if secret:
                text = text.replace(secret, "***")
        return text

    def _failure(self, what: str, status: int, body: bytes) -> str:
        """오류 응답을 짧은 문구로 줄인다 (키 값 제거)."""
        message = ""
        try:
            parsed = json.loads(body)
            if isinstance(parsed, dict) and isinstance(parsed.get("error"), dict):
                message = str(parsed["error"].get("message", ""))[:160]
        except ValueError:
            pass
        return self._scrub(f"{what} 오류: HTTP {status} {message}".strip())

    def search(self, line_name: str) -> dict[str, Any]:
        """노선 하나를 검색한다. 실패하면 한 번만 다시 해 본다.

        연결 실패와 5xx 만 다시 해 본다. 4xx(한도 초과 등)는 바로 멈춘다.

        Args:
            line_name: 노선 이름.

        Returns:
            search 응답.

        Raises:
            YoutubeError: 호출 상한에 닿았거나, 다시 해 봐도 실패했을 때.
        """
        url = search_url(line_name)
        headers = {"x-goog-api-key": self._youtube_key, "User-Agent": USER_AGENT}
        reason = ""
        for _ in range(2):
            if self.search_calls_before + self.search_calls >= self.search_budget:
                raise YoutubeError(f"search 호출 한도({self.search_budget}회)에 닿았다")
            self.search_calls += 1
            try:
                status, body = self._transport(url, headers, None, 60.0)
            except TransportError as exc:
                reason = self._scrub(f"유튜브 search 연결 실패: {exc}")
                continue
            if status == 200:
                try:
                    payload = json.loads(body)
                except ValueError:
                    payload = None
                if isinstance(payload, dict):
                    return payload
                reason = "유튜브 search 응답이 JSON 객체가 아니다"
                continue
            reason = self._failure("유튜브 search", status, body)
            if status < 500:
                break
        raise YoutubeError(reason)

    def _select_batch_once(
        self,
        model: str,
        data: bytes,
        items: Sequence[tuple[str, str, Sequence[Candidate]]],
    ) -> dict[str, tuple[list[Pick], int]]:
        """Gemini 를 묶음으로 한 번 부른다.

        Raises:
            _SelectAttemptError: 실패. 503·연결 실패·한도 문구 없는 429 면 retryable 이 참,
                한도 초과 429("quota")면 quota 가 참.
        """
        url = f"{GEMINI_ENDPOINT}/{model}:generateContent"
        headers = {
            "x-goog-api-key": self._gemini_key,
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        }
        self.gemini_calls += 1
        try:
            status, body = self._transport(url, headers, data, 120.0)
        except TransportError as exc:
            raise _SelectAttemptError(self._scrub(f"Gemini 연결 실패: {exc}"), True) from exc
        if status != 200:
            quota = status == 429 and "quota" in body.decode("utf-8", "replace").lower()
            raise _SelectAttemptError(
                self._failure("Gemini", status, body),
                status in _GEMINI_RETRY_STATUSES and not quota,
                quota=quota,
            )
        try:
            payload = json.loads(body)
        except ValueError as exc:
            raise _SelectAttemptError("Gemini 응답이 JSON 이 아니다", False) from exc
        if not isinstance(payload, dict):
            raise _SelectAttemptError("Gemini 응답이 JSON 객체가 아니다", False)
        try:
            return parse_batch_picks(payload, items)
        except YoutubeError as exc:
            raise _SelectAttemptError(str(exc), False) from exc

    def select_batch(
        self, items: Sequence[tuple[str, str, Sequence[Candidate]]]
    ) -> tuple[dict[str, tuple[list[Pick], int]], str]:
        """노선 묶음을 Gemini 한 번으로 선별한다. 검색 도구는 쓰지 않는다.

        503·연결 실패·한도 문구 없는 429 는 20·40·80초 뒤에 다시 해 본다(3회까지). 그래도
        안 되거나 다른 실패면 모델을 GEMINI_FALLBACK_MODEL 로 한 번 바꿔 본다. 한도 초과
        429("quota")는 기다리지도 다시 하지도 않고 바로 모델을 한 번 바꿔 본다.

        Args:
            items: (노선 id, 노선 이름, 검색 후보) 목록.

        Returns:
            (노선별 결과 — parse_batch_picks 와 같다, 답을 준 모델).

        Raises:
            GeminiQuotaError: 바꾼 모델도 한도 초과 429 일 때.
            YoutubeError: 바꾼 모델로도 쓸 수 있는 답을 못 받았을 때.
        """
        data = json.dumps(
            {
                "contents": [{"parts": [{"text": build_batch_prompt(items)}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            },
            ensure_ascii=False,
        ).encode("utf-8")
        waits = list(GEMINI_RETRY_DELAYS_S)
        while True:
            try:
                return self._select_batch_once(GEMINI_MODEL, data, items), GEMINI_MODEL
            except _SelectAttemptError as exc:
                if exc.quota or not exc.retryable or not waits:
                    break
                self._sleep(waits.pop(0))
        try:
            result = self._select_batch_once(GEMINI_FALLBACK_MODEL, data, items)
        except _SelectAttemptError as exc:
            if exc.quota:
                raise GeminiQuotaError(exc.reason) from exc
            raise YoutubeError(exc.reason) from exc
        return result, GEMINI_FALLBACK_MODEL

    def lookup(self, video_id: str) -> tuple[str, str] | None:
        """oEmbed 로 영상이 실재하는지 확인한다.

        Args:
            video_id: 영상 id.

        Returns:
            (제목, 채널) — 확인하지 못하면 None.
        """
        query = urllib.parse.urlencode({"url": watch_url(video_id), "format": "json"})
        url = f"{OEMBED_ENDPOINT}?{query}"
        for _ in range(2):
            self.oembed_calls += 1
            try:
                status, body = self._transport(url, {"User-Agent": USER_AGENT}, None, 30.0)
            except TransportError:
                continue
            if status != 200:
                return None
            try:
                payload = json.loads(body)
            except ValueError:
                return None
            if not isinstance(payload, dict):
                return None
            title = str(payload.get("title") or "").strip()
            channel = str(payload.get("author_name") or "").strip()
            return (title, channel) if title and channel else None
        return None


def _load_cache(path: Path | None) -> dict[str, Any]:
    """저장 파일을 읽는다. 없으면 빈 틀.

    Raises:
        YoutubeError: 파일이 있는데 읽을 수 없거나 틀이 다를 때(검색을 다시 하지 않으려고 멈춘다).
    """
    empty: dict[str, Any] = {"search_calls": 0, "gemini_calls": 0, "searches": {}, "selections": {}}
    if path is None or not path.exists():
        return empty
    try:
        cache = json.loads(path.read_text(encoding="utf-8"))
        usable = (
            isinstance(cache, dict)
            and isinstance(cache.get("search_calls"), int)
            and isinstance(cache.get("gemini_calls"), int)
            and isinstance(cache.get("searches"), dict)
            and isinstance(cache.get("selections"), dict)
        )
    except (OSError, ValueError):
        usable = False
    if not usable:
        raise YoutubeError(f"검색 저장 파일을 읽을 수 없다: {path.name}")
    return dict(cache)


def collect(
    lines: Sequence[tuple[str, str]], client: Client, cache_path: Path | None = None
) -> Report:
    """노선마다 검색 1회 → 묶음 선별 → 실재 확인을 한다.

    1단계: 노선마다 검색한다. 검색이 (한 번 다시 해 본 뒤에도) 실패하면 거기서 멈추고, 남은
    노선은 시도하지 않은 것으로 적는다. 2단계: 선별이 없는 노선을 SELECT_BATCH_LINES 개씩
    묶어 Gemini 를 부른다. 묶음이 실패하면 그 묶음의 노선만 "선별 실패"로 적고, 한도 초과면
    남은 묶음은 부르지 않고 모두 선별 실패로 적는다. 응답에서 빠진 노선도 선별 실패다.
    3단계: 선별이 있는 노선만 실재 확인(oEmbed)한다.

    Args:
        lines: (노선 id, 노선 이름) 목록.
        client: 외부 호출 묶음.
        cache_path: 검색 결과·선별 결과·호출 누계를 적어 두는 파일. 저장된 노선은 search 를
            다시 부르지 않고, 선별이 끝난 노선은 Gemini 에 다시 묻지 않는다. 호출할 때마다
            고쳐 쓴다.

    Returns:
        수집 결과.

    Raises:
        YoutubeError: 새로 검색할 노선 수가 남은 search 호출 상한을 넘을 때(아무것도 부르지
            않는다), 또는 저장 파일을 읽을 수 없을 때.
    """
    cache = _load_cache(cache_path)
    searches: dict[str, Any] = cache["searches"]
    selections: dict[str, Any] = cache["selections"]
    before_search = int(cache["search_calls"]) + client.search_calls
    before_gemini = int(cache["gemini_calls"]) - client.gemini_calls
    client.search_calls_before = int(cache["search_calls"])
    start_search = client.search_calls

    def save() -> None:
        cache["search_calls"] = before_search + client.search_calls - start_search
        cache["gemini_calls"] = before_gemini + client.gemini_calls
        if cache_path is not None:
            text = json.dumps(cache, ensure_ascii=False, indent=1) + "\n"
            write_text_stable(cache_path, text)

    fresh = sum(1 for line_id, _ in lines if line_id not in searches)
    if fresh > client.search_budget - before_search:
        raise YoutubeError(
            f"검색할 노선 {fresh}개가 남은 search 호출 한도"
            f"({client.search_budget}회 중 {before_search}회 씀)를 넘는다"
        )

    report = Report()
    by_line: dict[str, list[Candidate]] = {}
    stopped = False
    # 1단계: 검색
    for line_id, name in lines:
        result = LineResult(line_id=line_id, name=name, query=search_query(name))
        report.lines.append(result)
        if stopped:
            result.error = _STOPPED
            continue
        if line_id in searches:
            report.cached.append(line_id)
        else:
            try:
                payload = client.search(name)
            except YoutubeError as exc:
                result.error = str(exc)
                stopped = True
                save()
                continue
            searches[line_id] = {
                "query": result.query,
                "candidates": [asdict(c) for c in parse_search(payload)],
            }
            # 선별에 들어가기 전에 적어 둔다 — 선별이 실패해도 search 를 다시 부르지 않는다
            save()
        candidates = [Candidate(**c) for c in searches[line_id]["candidates"]]
        by_line[line_id] = candidates
        result.candidates = len(candidates)

    # 2단계: 묶음 선별 — 앞선 실행에서 끝낸 노선과 후보 없는 노선은 빼고
    picks_by: dict[str, tuple[list[Pick], int, str]] = {}
    pending: list[tuple[str, str, list[Candidate]]] = []
    for result in report.lines:
        cands = by_line.get(result.line_id)
        if result.error is not None or cands is None:
            continue
        if result.line_id in selections:
            # 앞선 실행에서 끝낸 선별 — Gemini 에 다시 묻지 않는다
            saved = selections[result.line_id]
            known = {c.id for c in cands}
            picks = [Pick(p["id"], p["why"]) for p in saved["picks"] if p["id"] in known]
            picks_by[result.line_id] = (
                picks,
                int(saved["outside_list"]),
                str(saved.get("model", "")),
            )
        elif cands:
            pending.append((result.line_id, result.name, cands))
    results_by_id = {r.line_id: r for r in report.lines}
    for start in range(0, len(pending), SELECT_BATCH_LINES):
        chunk = pending[start : start + SELECT_BATCH_LINES]
        try:
            answers, model = client.select_batch(chunk)
        except GeminiQuotaError as exc:
            # 한도 초과 — 남은 묶음은 부르지 않고 모두 같은 사유로 선별 실패
            for line_id, _name, _cands in pending[start:]:
                results_by_id[line_id].error = f"{_SELECT_FAILED} — {exc}"
            save()
            break
        except YoutubeError as exc:
            for line_id, _name, _cands in chunk:
                results_by_id[line_id].error = f"{_SELECT_FAILED} — {exc}"
            save()
            continue
        for line_id, _name, _cands in chunk:
            result = results_by_id[line_id]
            if line_id not in answers:
                result.error = f"{_SELECT_FAILED} — 응답에 이 노선이 없다"
                continue
            picks, outside = answers[line_id]
            result.outside_list = outside
            result.model = model
            selections[line_id] = {
                "model": model,
                "picks": [asdict(p) for p in picks],
                "outside_list": outside,
            }
            picks_by[line_id] = (picks, outside, model)
        save()

    # 3단계: 실재 확인 — 선별이 있는 노선만
    for result in report.lines:
        if result.error is not None or result.line_id not in picks_by:
            continue
        picks, outside, model = picks_by[result.line_id]
        result.outside_list = outside
        result.model = model
        by_id = {c.id: c for c in by_line[result.line_id]}
        for pick in picks:
            found = client.lookup(pick.id)
            if found is None:
                result.not_found += 1
                continue
            video = {
                "title": found[0],
                "channel": found[1],
                "url": watch_url(pick.id),
                "published": by_id[pick.id].published,
            }
            result.picks.append((video, pick.why))
    save()
    report.search_calls = client.search_calls - start_search
    report.gemini_calls = client.gemini_calls
    report.oembed_calls = client.oembed_calls
    report.total_search_calls = int(cache["search_calls"])
    report.total_gemini_calls = int(cache["gemini_calls"])
    return report


def _cell(text: str) -> str:
    """표 칸에 넣을 수 있게 세로줄과 줄바꿈을 바꾼다."""
    return " ".join(text.replace("|", "/").split())


def _state_word(result: LineResult) -> str:
    """실패한 노선을 한 낱말로 적는다."""
    failed_select = result.error is not None and result.error.startswith(_SELECT_FAILED)
    return _SELECT_FAILED if failed_select else "실패"


API_METHOD: Final[tuple[str, ...]] = (
    "검색: YouTube Data API v3 search — `<노선 이름> 공사` · "
    f"{PUBLISHED_AFTER} 이후 · 한국어(regionCode=KR, relevanceLanguage=ko) · "
    f"최신순 {SEARCH_MAX_RESULTS}개, 노선당 1회.",
    f"선별: Gemini `{GEMINI_MODEL}`(검색 도구 없이, 목록 안에서만 고름) — 노선 "
    f"{SELECT_BATCH_LINES}개씩 한 번에 묶어 부르고, 노선당 최대 {MAX_PICKS}개. 목록 밖 id 는 "
    f"버린다. 503·연결 실패는 {'·'.join(str(int(d)) for d in GEMINI_RETRY_DELAYS_S)}초 뒤 다시 "
    f"해 보고, 그래도 안 되면 `{GEMINI_FALLBACK_MODEL}` 로 한 번 바꿔 본다. 하루 한도 초과(429 "
    "quota)는 기다리지도 다시 하지도 않고 모델만 한 번 바꿔 보며, 그것도 한도면 남은 묶음은 "
    "부르지 않는다. 그래도 안 되면 그 노선은 싣지 않는다.",
)


def render_markdown(report: Report, as_of: str, method: Sequence[str] = API_METHOD) -> str:
    """수집 기록(노선별 표·검색어·호출 횟수)을 마크다운으로 만든다.

    Args:
        report: 수집 결과.
        as_of: 기준일 YYYY-MM-DD.
        method: 검색·선별 방법을 적은 줄.

    Returns:
        마크다운 본문(끝에 줄바꿈 하나).
    """
    ok = [r for r in report.lines if r.error is None]
    out = [
        f"# 유튜브 수집 — 공사 중 노선 ({as_of})",
        "",
        *method,
        "실재 확인: `https://www.youtube.com/oembed` — 실패한 영상은 뺀다. "
        "제목·채널은 oEmbed 응답 값이다.",
        "",
        "영상은 단서이자 링크용이다. 제목의 공정률·개통 시점은 영상의 주장일 뿐이며 "
        "등급·단계·개통 목표의 근거로 쓰지 않는다.",
        "",
        "## 호출 횟수",
        "",
        f"- search 호출 누계: {report.total_search_calls}회 (상한 {SEARCH_BUDGET}회, 다시 해 본 것 "
        f"포함 · 이번 실행 {report.search_calls}회)",
        f"- Gemini 호출 누계: {report.total_gemini_calls}회 (이번 실행 {report.gemini_calls}회)",
        f"- oEmbed 호출(이번 실행): {report.oembed_calls}회",
        f"- 대상 노선: {len(report.lines)}개 · 성공 {len(ok)}개 · 실패 {len(report.failed)}개",
        f"- 실은 영상: {sum(len(r.picks) for r in ok)}개",
        "- 노선별 영상 수: "
        + " · ".join(
            f"{_cell(r.name)} {len(r.picks) if r.error is None else _state_word(r)}"
            for r in report.lines
        ),
    ]
    failed_select = report.select_failed
    out.append(
        f"- 선별 실패 노선: {len(failed_select)}개"
        + (" — " + ", ".join(_cell(r.name) for r in failed_select) if failed_select else "")
    )
    if report.cached:
        out.append(
            "- 저장해 둔 검색 결과를 쓴 노선(앞선 실행에서 노선당 1회 검색, 이번에는 search 를 "
            f"부르지 않음): {len(report.cached)}개"
        )
    out += [
        "",
        "## 노선별 요약",
        "",
        "| 노선 | id | 검색어 | 검색 결과 | 실은 영상 | 목록 밖 id(버림) "
        "| 실재 확인 실패(뺌) | 선별 모델 | 상태 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in report.lines:
        if r.error is None:
            state = "성공"
        elif r.error.startswith(_SELECT_FAILED):
            state = _cell(r.error)
        else:
            state = f"실패 — {_cell(r.error)}"
        model = f"`{r.model}`" if r.model else "-"
        out.append(
            f"| {_cell(r.name)} | {r.line_id} | `{_cell(r.query)}` | {r.candidates} | "
            f"{len(r.picks)} | {r.outside_list} | {r.not_found} | {model} | {state} |"
        )
    for r in ok:
        out += ["", f"## {r.name} (`{r.line_id}`)", ""]
        if not r.picks:
            out.append("고른 영상 없음.")
            continue
        out += ["| 제목 | 채널 | 게시일 | URL | 고른 이유(Gemini) |", "|---|---|---|---|---|"]
        for video, why in r.picks:
            out.append(
                f"| {_cell(video['title'])} | {_cell(video['channel'])} | {video['published']} | "
                f"{video['url']} | {_cell(why)} |"
            )
    return "\n".join(out) + "\n"


def write_report(
    report: Report, research: Path, as_of: str, method: Sequence[str] = API_METHOD
) -> int:
    """수집 결과를 youtube-<기준일>.json · .md 로 쓰고 요약을 출력한다.

    Args:
        report: 수집 결과.
        research: 산출물 폴더.
        as_of: 기준일 YYYY-MM-DD.
        method: 기록에 적을 검색·선별 방법.

    Returns:
        종료 코드 — 실패한 노선이 있으면 1.
    """
    write_text_stable(
        research / f"youtube-{as_of}.json",
        json.dumps(report.videos, ensure_ascii=False, indent=2) + "\n",
    )
    write_text_stable(research / f"youtube-{as_of}.md", render_markdown(report, as_of, method))
    print(
        f"search 호출 {report.search_calls}회(누계 {report.total_search_calls}회) · "
        f"Gemini {report.gemini_calls}회(누계 {report.total_gemini_calls}회)"
    )
    for r in report.lines:
        state = f"{len(r.picks)}개" if r.error is None else f"실패 — {r.error}"
        print(f"  {r.line_id}: 검색 {r.candidates} → {state}")
    return 1 if report.failed else 0


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="pipeline.youtube",
        description="공사 중 노선의 유튜브 영상을 모은다 (노선당 검색 1회 → 선별 → 실재 확인).",
    )
    parser.add_argument("--as-of", required=True, help="기준일 YYYY-MM-DD")
    parser.add_argument("--root", type=Path, default=Path("."), help="프로젝트 루트")
    parser.add_argument(
        "--youtube-env", type=Path, help="YOUTUBE_API_KEY 가 든 env 파일 (읽기만 한다)"
    )
    parser.add_argument(
        "--cache",
        type=Path,
        help="검색 결과 저장 파일 (기본: research/youtube-<기준일>-search-cache.json)",
    )
    args = parser.parse_args(argv)
    try:
        datetime.date.fromisoformat(args.as_of)
    except ValueError:
        parser.error(f"--as-of 는 YYYY-MM-DD 여야 한다: {args.as_of!r}")
    if len(args.as_of) != 10:
        parser.error(f"--as-of 는 YYYY-MM-DD 여야 한다: {args.as_of!r}")
    return args


def main(
    argv: Sequence[str] | None = None,
    transport: Transport = curl_transport,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """명령줄 진입점.

    Args:
        argv: 인자 목록. None 이면 sys.argv.
        transport: 요청을 보내는 함수(테스트에서는 stub).
        sleep: 다시 해 보기 전에 기다리는 함수(테스트에서는 stub).

    Returns:
        종료 코드 — 실패한 노선이 있으면 1.
    """
    args = _parse_args(argv)
    root: Path = args.root
    youtube_env: Path = args.youtube_env or root.resolve().parent / "utube-trend-tracer" / ".env"
    try:
        doc = json.loads((root / "data" / "lines.json").read_text(encoding="utf-8"))
        client = Client(
            youtube_key=read_env_key(youtube_env, "YOUTUBE_API_KEY"),
            gemini_key=read_env_key(root / ".env.local", "GEMINI_API_KEY"),
            transport=transport,
            sleep=sleep,
        )
        research = root / "research"
        cache_path: Path = args.cache or research / f"youtube-{args.as_of}-search-cache.json"
        report = collect(construction_lines(doc), client, cache_path=cache_path)
    except YoutubeError as exc:
        print(f"중단: {exc}", file=sys.stderr)
        return 1
    return write_report(report, research, args.as_of)


if __name__ == "__main__":
    sys.exit(main())
