"""Overpass — 질의문 만들기, 받기, 원본 저장, 응답 파싱 (CONTRACT §6).

네트워크를 쓰는 것은 fetch 뿐이고(urllib), 파일을 쓰는 것은 save_raw 뿐이다.
요청에는 일반 이름의 User-Agent 만 싣는다 — 개인·프로젝트 식별 정보를 넣지 않는다.
"""

from __future__ import annotations

import http.client
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Final, Literal

from pipeline.schema import OverpassElement, Station, Way

DEFAULT_ENDPOINT: Final[str] = "https://overpass-api.de/api/interpreter"
# 일반 이름만 쓴다 (개인정보·연락처 금지)
USER_AGENT: Final[str] = "rail-map-pipeline/0.1"
# 수도권 범위 (남, 서, 북, 동) — docs/MEASURE.md §1
CAPITAL_BBOX: Final[tuple[float, float, float, float]] = (37.0, 126.45, 37.95, 127.45)
DEFAULT_RAILWAY_VALUES: Final[tuple[str, ...]] = (
    "subway",
    "rail",
    "light_rail",
    "construction",
    "proposed",
)
# 서버 쪽 질의 제한 시간(초). 받는 쪽 제한 시간(fetch 의 timeout_s)보다 짧게 둔다.
QUERY_TIMEOUT_S: Final[int] = 170

PlannedKind = Literal["construction", "proposed"]
Opener = Callable[[urllib.request.Request, float], bytes]

_RAILWAY_VALUE_RE = re.compile(r"[a-z_]+")
_STATION_RAILWAY: Final[frozenset[str]] = frozenset({"station", "halt"})
# 다시 해 볼 만한 HTTP 상태 (과부하·한도·게이트웨이)
_RETRY_STATUS: Final[frozenset[int]] = frozenset({429, 500, 502, 503, 504})
# 질의가 한도에 걸렸을 때 Overpass 가 200 응답의 remark 에 적는 말
_RUNTIME_ERROR: Final[str] = "runtime error"


class OverpassError(RuntimeError):
    """Overpass 에서 쓸 수 있는 응답을 받지 못했다."""


def build_query(
    bbox: tuple[float, float, float, float],
    railway_values: Sequence[str] = DEFAULT_RAILWAY_VALUES,
) -> str:
    """수도권 철도 선형·역·한강을 받는 Overpass QL 질의문을 만든다.

    받는 것: railway 값이 railway_values 인 way(service 태그가 있는 측선·기지선 제외),
    이름에 "한강" 이 든 강 way, 운영 역 node(station·halt), 공사·계획 역 node.

    Args:
        bbox: (남, 서, 북, 동) 위도·경도.
        railway_values: way 의 railway 태그 값들. 영문 소문자와 밑줄만.

    Returns:
        질의문. 같은 인자면 같은 문자열.

    Raises:
        ValueError: bbox 가 유한하지 않거나 남 >= 북·서 >= 동 일 때,
            railway_values 가 비었거나 허용하지 않는 글자가 들었을 때.
    """
    south, west, north, east = bbox
    if not all(math.isfinite(v) for v in bbox) or south >= north or west >= east:
        raise ValueError(f"bbox 는 (남, 서, 북, 동) 이어야 한다: {bbox}")
    if not railway_values or not all(_RAILWAY_VALUE_RE.fullmatch(v) for v in railway_values):
        raise ValueError(f"railway_values 는 영문 소문자·밑줄 값이어야 한다: {railway_values!r}")
    box = f"({south},{west},{north},{east})"
    values = "|".join(railway_values)
    return (
        f"[out:json][timeout:{QUERY_TIMEOUT_S}];\n"
        "(\n"
        f'  way["railway"~"^({values})$"][!"service"]{box};\n'
        f'  way["waterway"="river"]["name"~"한강|Han"]{box};\n'
        f'  node["railway"~"^(station|halt)$"]{box};\n'
        f'  node["construction:railway"~"station"]{box};\n'
        f'  node["proposed:railway"~"station"]{box};\n'
        ");\n"
        "out tags geom;\n"
    )


def _urlopen(request: urllib.request.Request, timeout_s: float) -> bytes:
    # 기본 받기 — fetch 가 http(s) 주소만 넘긴다
    with urllib.request.urlopen(request, timeout=timeout_s) as response:
        body: bytes = response.read()
    return body


def fetch(
    query: str,
    *,
    endpoint: str = DEFAULT_ENDPOINT,
    retries: int = 3,
    timeout_s: float = 180.0,
    backoff_s: float = 5.0,
    opener: Opener | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """질의문을 Overpass 에 보내 응답 JSON 을 받는다.

    과부하(429·5xx)·연결 오류·시간 초과·JSON 이 아닌 본문·한도에 걸려 잘린 응답
    (remark 에 runtime error)이면 기다렸다가 다시 한다.
    기다리는 시간은 backoff_s 에서 시작해 두 배씩 늘어난다.

    Args:
        query: Overpass QL 질의문.
        endpoint: Overpass interpreter 주소. http·https 만.
        retries: 첫 시도 뒤 다시 해 보는 횟수.
        timeout_s: 한 번 받을 때의 제한 시간(초).
        backoff_s: 첫 재시도 전 기다리는 시간(초).
        opener: 요청을 보내 본문 바이트를 돌려주는 함수. 테스트에서 가짜로 바꾼다.
        sleep: 기다리는 함수. 테스트에서 가짜로 바꾼다.

    Returns:
        응답 JSON (최상위 dict, elements 리스트 포함).

    Raises:
        ValueError: endpoint 가 http·https 가 아니거나 retries 가 음수일 때.
        OverpassError: 다시 해도 받지 못했거나, 다시 해 볼 수 없는 HTTP 오류일 때.
    """
    if urllib.parse.urlsplit(endpoint).scheme not in ("http", "https"):
        raise ValueError(f"endpoint 는 http·https 주소여야 한다: {endpoint!r}")
    if retries < 0:
        raise ValueError(f"retries 는 0 이상이어야 한다: {retries}")
    send = opener if opener is not None else _urlopen
    data = urllib.parse.urlencode({"data": query}).encode("utf-8")
    attempts = retries + 1
    last_error = ""
    for attempt in range(attempts):
        if attempt > 0:
            sleep(backoff_s * 2 ** (attempt - 1))
        request = urllib.request.Request(
            endpoint, data=data, headers={"User-Agent": USER_AGENT}, method="POST"
        )
        try:
            body = send(request, timeout_s)
        except urllib.error.HTTPError as exc:
            if exc.code not in _RETRY_STATUS:
                raise OverpassError(f"Overpass HTTP {exc.code}") from exc
            last_error = f"HTTP {exc.code}"
            continue
        except (
            urllib.error.URLError,
            TimeoutError,
            ConnectionError,
            http.client.HTTPException,
        ) as exc:
            # HTTPException: 본문을 받다가 끊긴 경우 (IncompleteRead 등)
            last_error = f"{type(exc).__name__}: {exc}"
            continue
        try:
            payload = json.loads(body)
        except ValueError:
            last_error = "본문이 JSON 이 아니다"
            continue
        if not (isinstance(payload, dict) and isinstance(payload.get("elements"), list)):
            last_error = "응답에 elements 가 없다"
            continue
        remark = payload.get("remark")
        if isinstance(remark, str) and _RUNTIME_ERROR in remark:
            # 시간·메모리 한도에 걸려 elements 가 잘린 응답 — 그대로 쓰면 노선이 빠진다
            last_error = remark
            continue
        result: dict[str, Any] = payload
        return result
    raise OverpassError(f"Overpass 응답을 받지 못했다 ({attempts}번 시도, 마지막: {last_error})")


def save_raw(payload: dict[str, Any], path: str | Path) -> Path:
    """받은 원본 응답을 파일로 남긴다 (data/raw/ — 커밋하지 않는 곳).

    Args:
        payload: fetch 가 돌려준 응답.
        path: 저장할 경로. 상위 디렉토리가 없으면 만든다.

    Returns:
        저장한 경로.
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    target.write_bytes(text.encode("utf-8"))
    return target


def parse_ways(elements: Sequence[OverpassElement]) -> list[Way]:
    """응답 element 에서 way 를 뽑는다.

    Args:
        elements: Overpass 응답의 elements.

    Returns:
        type 이 way 이고 geometry 가 있는 것만, id 오름차순. tags 가 없으면 빈 dict.
    """
    ways = [
        Way(
            id=int(e["id"]),
            tags=dict(e.get("tags", {})),
            points=[(float(g["lat"]), float(g["lon"])) for g in e["geometry"]],
        )
        for e in elements
        if e["type"] == "way" and "geometry" in e
    ]
    ways.sort(key=lambda w: w.id)
    return ways


def _named_nodes(elements: Sequence[OverpassElement]) -> list[tuple[str, OverpassElement]]:
    # 이름과 좌표가 있는 node 를 id 오름차순으로
    nodes = [e for e in elements if e["type"] == "node" and "lat" in e and "lon" in e]
    nodes.sort(key=lambda e: e["id"])
    named: list[tuple[str, OverpassElement]] = []
    for e in nodes:
        name = e.get("tags", {}).get("name", "").strip()
        if name:
            named.append((name, e))
    return named


def parse_stations(elements: Sequence[OverpassElement]) -> list[Station]:
    """응답 element 에서 운영 역(railway=station·halt node)을 뽑는다.

    Args:
        elements: Overpass 응답의 elements.

    Returns:
        이름이 있는 운영 역, node id 오름차순. lines 는 빈 튜플(OSM node 에는 노선이 없다).
    """
    return [
        Station(name, float(e["lat"]), float(e["lon"]))
        for name, e in _named_nodes(elements)
        if e.get("tags", {}).get("railway") in _STATION_RAILWAY
    ]


def parse_planned_stations(
    elements: Sequence[OverpassElement],
) -> list[tuple[Station, PlannedKind, str | None]]:
    """응답 element 에서 공사·계획 역 node 를 뽑는다.

    construction:railway=station 이면 공사, proposed:railway=station 이면 계획이다.

    Args:
        elements: Overpass 응답의 elements.

    Returns:
        (역, "construction" 또는 "proposed", OSM opening_date 또는 None), node id 오름차순.
        이름이 없는 node 는 뺀다. 이름은 OSM 에 적힌 그대로다(역 번호만 적힌 것도 있다).
    """
    planned: list[tuple[Station, PlannedKind, str | None]] = []
    for name, e in _named_nodes(elements):
        tags = e.get("tags", {})
        kind: PlannedKind
        if tags.get("construction:railway") == "station":
            kind = "construction"
        elif tags.get("proposed:railway") == "station":
            kind = "proposed"
        else:
            continue
        opening = tags.get("opening_date", "").strip() or None
        planned.append((Station(name, float(e["lat"]), float(e["lon"])), kind, opening))
    return planned
