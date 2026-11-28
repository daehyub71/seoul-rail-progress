"""공유 픽스처 — tests/fixtures 의 가상 way·역을 schema 타입으로 읽어 준다.

참고 거리(dist_m 공식 기준, m):
    경도 0.01도(위도 37) = 888.04, 위도 0.01도 = 1111.95
    way 102 끝 ↔ way 103 시작 = 0.44 (기본 허용 오차 1 m 안)
    way 103 끝 ↔ way 104 시작 = 888.04 (이어지지 않는다)
    신규 다솔 ↔ 기존 다솔(기존1호선) = 34.52, ↔ 기존 다솔역(기존2호선) = 45.36
    신규 마루 ↔ 기존 새터 = 23.95 (이름은 다르고 거리만 가깝다)
    신규 나루역 ↔ 기존 나루 = 17759.93 (이름만 같은 먼 역)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pipeline.schema import Station, Way

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _load(name: str) -> dict[str, Any]:
    with (FIXTURES_DIR / name).open(encoding="utf-8") as f:
        data: dict[str, Any] = json.load(f)
    return data


def _stations(rows: list[dict[str, Any]]) -> list[Station]:
    return [Station(r["name"], float(r["lat"]), float(r["lon"]), tuple(r["lines"])) for r in rows]


@pytest.fixture
def fixtures_dir() -> Path:
    """픽스처 디렉토리 경로."""
    return FIXTURES_DIR


@pytest.fixture
def overpass_raw() -> dict[str, Any]:
    """Overpass 응답 모양 그대로의 원본 (overpass 모듈 테스트용)."""
    return _load("ways.json")


@pytest.fixture
def ways() -> list[Way]:
    """way 6개 — 가상선 101~104, 가상지선 105, 기존1호선 106."""
    return [
        Way(
            id=int(e["id"]),
            tags=dict(e["tags"]),
            points=[(float(g["lat"]), float(g["lon"])) for g in e["geometry"]],
        )
        for e in _load("ways.json")["elements"]
    ]


@pytest.fixture
def new_line_ways(ways: list[Way]) -> list[Way]:
    """가상선 way 4개 (101~104)."""
    return [w for w in ways if w.tags.get("name") == "가상선"]


@pytest.fixture
def new_stations() -> list[Station]:
    """신규 역 4개 — 가람·나루역·다솔·마루."""
    return _stations(_load("stations.json")["new"])


@pytest.fixture
def existing_stations() -> list[Station]:
    """기존 역 4줄 — 다솔(기존1호선)·다솔역(기존2호선)·새터·나루(먼 곳)."""
    return _stations(_load("stations.json")["existing"])
