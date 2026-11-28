"""naming 테스트 — OSM 이름을 화면에 쓸 노선 이름으로 정리하는 규칙."""

from __future__ import annotations

import pytest

from pipeline.naming import (
    EXISTING_LINE_GROUPS,
    OTHER_EXISTING_LINE,
    existing_line_name,
    new_line_name,
)


@pytest.mark.parametrize(
    ("osm_name", "expected"),
    [
        ("수도권광역급행철도에이선", "GTX-A"),
        ("수도권광역급행철도비선", "GTX-B"),
        ("수도권광역급행철도씨선", "GTX-C"),
        ("서울 지하철 7호선 도봉산옥정선", "도봉산옥정선"),
        ("도봉산옥정선", "도봉산옥정선"),
        ("서울 경전철 동북선", "동북선"),
        ("위례선 지선", "위례선"),
        ("서울 지하철 7호선", "7호선 연장"),
        ("9호선", "9호선 연장"),
        ("신분당선", "신분당선 연장"),
        ("수도권 전철 1호선 동탄 연장", "1호선 동탄 연장"),
        ("서울 지하철 8호선 의정부 연장안", "8호선 의정부 연장"),
        ("경강선", "경강선 연장"),
        ("서해선", "서해선 연장"),
        ("별내선", "별내선 연장"),
        ("신안산선", "신안산선"),
        ("  신안산선 ", "신안산선"),
    ],
)
def test_naming_new_line_name(osm_name: str, expected: str) -> None:
    assert new_line_name(osm_name) == expected


@pytest.mark.parametrize("osm_name", [None, "", "   ", "병점기지선", "가상기지선", "탑석", "풍양"])
def test_naming_new_line_name_excluded(osm_name: str | None) -> None:
    # 이름 없는 way, 차량기지선, 역 이름이 붙은 way 는 신규 노선이 아니다
    assert new_line_name(osm_name) is None


def test_naming_new_line_name_station_suffix_excluded() -> None:
    assert new_line_name("회천중앙역") is None


@pytest.mark.parametrize(
    ("osm_name", "expected"),
    [
        ("경부선", "1호선"),
        ("서울 지하철 1호선", "1호선"),
        ("성수지선", "2호선"),
        ("일산선", "3호선"),
        ("안산선;수인선", "4호선"),
        ("하남선", "5호선"),
        ("별내선", "8호선"),
        ("분당선", "수인분당선"),
        ("경의선", "경의중앙선"),
        ("인천국제공항선", "공항철도"),
        ("수도권광역급행철도에이선", "GTX-A"),
        ("김포 골드라인", "경전철"),
        ("교외선", OTHER_EXISTING_LINE),
        (None, OTHER_EXISTING_LINE),
        ("", OTHER_EXISTING_LINE),
    ],
)
def test_naming_existing_line_name(osm_name: str | None, expected: str) -> None:
    assert existing_line_name(osm_name) == expected


def test_naming_existing_groups_have_no_duplicate_osm_names() -> None:
    # 한 OSM 이름이 두 묶음에 들어가면 어느 쪽으로 갈지 정해지지 않는다
    seen: set[str] = set()
    for _, osm_names in EXISTING_LINE_GROUPS:
        for name in osm_names:
            assert name not in seen
            seen.add(name)
    labels = [label for label, _ in EXISTING_LINE_GROUPS]
    assert len(labels) == len(set(labels))
    assert OTHER_EXISTING_LINE not in labels
