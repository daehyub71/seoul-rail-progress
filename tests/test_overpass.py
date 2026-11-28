"""overpass 테스트 — 질의문, 받기(응답 stub), 원본 저장, 파싱. 실제 네트워크는 쓰지 않는다."""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from pipeline.overpass import (
    CAPITAL_BBOX,
    USER_AGENT,
    OverpassError,
    build_query,
    fetch,
    parse_planned_stations,
    parse_stations,
    parse_ways,
    save_raw,
)
from pipeline.schema import OverpassElement, Station


class _Stub:
    """urlopen 자리에 넣는 가짜 — 준 응답을 차례로 돌려주고 받은 요청을 적어 둔다."""

    def __init__(self, replies: list[bytes | Exception]) -> None:
        self.replies = list(replies)
        self.requests: list[tuple[urllib.request.Request, float]] = []

    def __call__(self, request: urllib.request.Request, timeout_s: float) -> bytes:
        self.requests.append((request, timeout_s))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def _http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://example.invalid", code, "x", None, None)  # type: ignore[arg-type]


OK = json.dumps({"version": 0.6, "elements": []}).encode()


# ------------------------------------------------------------------ build_query
def test_overpass_build_query_matches_measured_query() -> None:
    q = build_query(CAPITAL_BBOX, ["subway", "rail", "light_rail", "construction", "proposed"])
    box = "(37.0,126.45,37.95,127.45)"
    assert q.startswith("[out:json][timeout:170];")
    assert (
        f'way["railway"~"^(subway|rail|light_rail|construction|proposed)$"][!"service"]{box};' in q
    )
    assert f'way["waterway"="river"]["name"~"한강|Han"]{box};' in q
    assert f'node["railway"~"^(station|halt)$"]{box};' in q
    assert f'node["construction:railway"~"station"]{box};' in q
    assert f'node["proposed:railway"~"station"]{box};' in q
    assert q.rstrip().endswith("out tags geom;")


def test_overpass_build_query_default_values_and_determinism() -> None:
    assert build_query(CAPITAL_BBOX) == build_query(CAPITAL_BBOX)
    assert "subway|rail|light_rail|construction|proposed" in build_query(CAPITAL_BBOX)


@pytest.mark.parametrize(
    "bbox",
    [(38.0, 126.0, 37.0, 127.0), (37.0, 127.0, 38.0, 126.0), (37.0, 126.0, float("nan"), 127.0)],
)
def test_overpass_build_query_rejects_bad_bbox(bbox: tuple[float, float, float, float]) -> None:
    with pytest.raises(ValueError):
        build_query(bbox)


@pytest.mark.parametrize("values", [[], ["rail", "x|y"], ['rail"]'], [""]])
def test_overpass_build_query_rejects_bad_values(values: list[str]) -> None:
    with pytest.raises(ValueError):
        build_query(CAPITAL_BBOX, values)


# ------------------------------------------------------------------------ fetch
def test_overpass_fetch_posts_query_with_generic_user_agent() -> None:
    stub = _Stub([OK])
    result = fetch("QUERY 한강", endpoint="https://example.invalid/api", opener=stub)
    assert result == {"version": 0.6, "elements": []}
    request, timeout_s = stub.requests[0]
    assert timeout_s == 180.0
    assert request.full_url == "https://example.invalid/api"
    assert request.get_method() == "POST"
    assert request.get_header("User-agent") == USER_AGENT == "rail-map-pipeline/0.1"
    assert isinstance(request.data, bytes)
    assert urllib.parse.parse_qs(request.data.decode()) == {"data": ["QUERY 한강"]}


def test_overpass_fetch_retries_then_succeeds() -> None:
    stub = _Stub([_http_error(429), urllib.error.URLError("down"), TimeoutError(), OK])
    slept: list[float] = []
    result = fetch("q", endpoint="https://example.invalid", opener=stub, sleep=slept.append)
    assert result["elements"] == []
    assert len(stub.requests) == 4
    assert slept == [5.0, 10.0, 20.0]


def test_overpass_fetch_retries_on_non_json_body() -> None:
    # Overpass 는 과부하 때 200 으로 HTML 오류 문서를 주기도 한다
    stub = _Stub([b"<html>busy</html>", OK])
    assert fetch("q", endpoint="https://example.invalid", opener=stub, sleep=lambda _: None) == {
        "version": 0.6,
        "elements": [],
    }


def test_overpass_fetch_gives_up_after_retries() -> None:
    stub = _Stub([_http_error(504)] * 3)
    with pytest.raises(OverpassError, match="3"):
        fetch("q", endpoint="https://example.invalid", retries=2, opener=stub, sleep=lambda _: None)
    assert len(stub.requests) == 3


def test_overpass_fetch_does_not_retry_client_error() -> None:
    stub = _Stub([_http_error(400), OK])
    with pytest.raises(OverpassError, match="400"):
        fetch("q", endpoint="https://example.invalid", opener=stub, sleep=lambda _: None)
    assert len(stub.requests) == 1


def test_overpass_fetch_rejects_body_without_elements() -> None:
    stub = _Stub([b'{"remark": "runtime error"}'] * 4)
    with pytest.raises(OverpassError):
        fetch("q", endpoint="https://example.invalid", opener=stub, sleep=lambda _: None)


@pytest.mark.parametrize(
    ("endpoint", "retries"),
    [("ftp://example.invalid", 3), ("file:///etc/hosts", 3), ("https://x", -1)],
)
def test_overpass_fetch_rejects_bad_arguments(endpoint: str, retries: int) -> None:
    stub = _Stub([OK])
    with pytest.raises(ValueError):
        fetch("q", endpoint=endpoint, retries=retries, opener=stub)
    assert stub.requests == []


def test_overpass_default_opener_is_not_called_in_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    # 기본 opener 가 urllib 을 쓰는지만 확인한다 (urlopen 을 가짜로 바꿔 네트워크 없이)
    seen: list[Any] = []

    class _Resp:
        def __enter__(self) -> _Resp:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            return OK

    def fake_urlopen(request: urllib.request.Request, timeout: float) -> _Resp:
        seen.append((request, timeout))
        return _Resp()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    assert fetch("q", endpoint="https://example.invalid", timeout_s=7.0)["elements"] == []
    assert seen[0][1] == 7.0


# --------------------------------------------------------------------- save_raw
def test_overpass_save_raw_roundtrip(tmp_path: Path) -> None:
    payload = {"elements": [{"type": "node", "id": 1, "tags": {"name": "가람"}}]}
    path = save_raw(payload, tmp_path / "raw" / "overpass-2026-11-28.json")
    assert path.exists()
    assert json.loads(path.read_text(encoding="utf-8")) == payload
    assert "가람" in path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------- parsing
def test_overpass_parse_ways_from_fixture(overpass_raw: dict[str, Any]) -> None:
    parsed = parse_ways(overpass_raw["elements"])
    assert [w.id for w in parsed] == [101, 102, 103, 104, 105, 106]
    assert parsed[1].points == [(37.0, 131.02), (37.0, 131.01)]
    assert parsed[0].tags["opening_date"] == "2028"


def test_overpass_parse_ways_sorts_and_skips() -> None:
    elements: list[OverpassElement] = [
        {"type": "way", "id": 9, "geometry": [{"lat": 1.0, "lon": 2.0}, {"lat": 1.5, "lon": 2.5}]},
        {"type": "node", "id": 1, "lat": 1.0, "lon": 2.0},
        {"type": "way", "id": 3, "tags": {"name": "x"}},
        {"type": "way", "id": 2, "tags": {"a": "b"}, "geometry": [{"lat": 3.0, "lon": 4.0}]},
    ]
    parsed = parse_ways(elements)
    assert [w.id for w in parsed] == [2, 9]
    assert parsed[0].tags == {"a": "b"}
    assert parsed[1].tags == {}


def test_overpass_parse_stations() -> None:
    elements: list[OverpassElement] = [
        {
            "type": "node",
            "id": 5,
            "lat": 37.2,
            "lon": 131.0,
            "tags": {"railway": "halt", "name": "나"},
        },
        {
            "type": "node",
            "id": 4,
            "lat": 37.1,
            "lon": 131.0,
            "tags": {"railway": "station", "name": "가"},
        },
        {"type": "node", "id": 6, "lat": 37.1, "lon": 131.0, "tags": {"railway": "station"}},
        {
            "type": "node",
            "id": 7,
            "lat": 37.3,
            "lon": 131.0,
            "tags": {"railway": "station", "name": " "},
        },
        {
            "type": "node",
            "id": 8,
            "lat": 37.4,
            "lon": 131.0,
            "tags": {"construction:railway": "station", "name": "다"},
        },
        {"type": "way", "id": 1, "tags": {"railway": "station", "name": "라"}},
    ]
    assert parse_stations(elements) == [Station("가", 37.1, 131.0), Station("나", 37.2, 131.0)]


def test_overpass_parse_planned_stations() -> None:
    elements: list[OverpassElement] = [
        {
            "type": "node",
            "id": 3,
            "lat": 37.2,
            "lon": 131.0,
            "tags": {"proposed:railway": "station", "railway": "proposed", "name": "풍"},
        },
        {
            "type": "node",
            "id": 2,
            "lat": 37.1,
            "lon": 131.0,
            "tags": {"construction:railway": "station", "name": "학", "opening_date": "2028"},
        },
        {
            "type": "node",
            "id": 1,
            "lat": 37.0,
            "lon": 131.0,
            "tags": {"railway": "station", "name": "가"},
        },
        {
            "type": "node",
            "id": 4,
            "lat": 37.0,
            "lon": 131.0,
            "tags": {"construction:railway": "station"},
        },
    ]
    assert parse_planned_stations(elements) == [
        (Station("학", 37.1, 131.0), "construction", "2028"),
        (Station("풍", 37.2, 131.0), "proposed", None),
    ]


# ------------------------------------------------------------------ 독립 검증에서 더한 것
def test_overpass_fetch_retries_on_runtime_error_remark() -> None:
    # Overpass 는 질의가 시간·메모리 한도에 걸리면 200 으로 잘린 elements 와 remark 를 준다
    cut = json.dumps(
        {"elements": [], "remark": "runtime error: Query timed out in 'query' at line 3"}
    ).encode()
    stub = _Stub([cut, OK])
    result = fetch("q", endpoint="https://example.invalid", opener=stub, sleep=lambda _: None)
    assert "remark" not in result
    assert len(stub.requests) == 2


def test_overpass_fetch_gives_up_on_repeated_runtime_error_remark() -> None:
    cut = json.dumps({"elements": [], "remark": "runtime error: out of memory"}).encode()
    stub = _Stub([cut] * 2)
    with pytest.raises(OverpassError, match="runtime error"):
        fetch("q", endpoint="https://example.invalid", retries=1, opener=stub, sleep=lambda _: None)


def test_overpass_fetch_retries_on_incomplete_read() -> None:
    # 본문을 받다가 끊기면 http.client 예외가 난다 (URLError·OSError 가 아니다)
    stub = _Stub([http.client.IncompleteRead(b"{"), OK])
    result = fetch("q", endpoint="https://example.invalid", opener=stub, sleep=lambda _: None)
    assert result["elements"] == []
    assert len(stub.requests) == 2
