"""노선 이름 정리 — OSM way 의 name 을 화면에 쓸 노선 이름으로 바꾼다.

OSM 이름은 같은 노선이 여러 이름으로 적혀 있거나(본선·지선·옛 선 이름),
신규 구간이 기존 노선 이름 그대로 적혀 있다. 여기서 묶고 풀어 쓴다.
순수 함수만 둔다. 이름표는 OSM 선형을 묶는 용도이고, 등급·단계의 근거가 아니다
(등급·단계는 data/lines.json 에서 공식 출처로 정한다).
"""

from __future__ import annotations

from typing import Final

# 운영 노선 묶음: (화면 이름, 그 노선에 속한 OSM name 들). 순서가 산출물 순서다.
EXISTING_LINE_GROUPS: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    (
        "1호선",
        ("경부선", "경인선", "경원선", "서울 지하철 1호선", "경부제2선", "경부본선", "경원본선"),
    ),
    ("2호선", ("2호선", "성수지선", "신정지선")),
    ("3호선", ("3호선", "서울 지하철 3호선", "일산선")),
    ("4호선", ("4호선", "과천선", "안산선", "안산선;수인선", "진접선")),
    ("5호선", ("5호선", "하남선", "마천지선")),
    ("6호선", ("6호선",)),
    ("7호선", ("7호선",)),
    ("8호선", ("8호선", "별내선")),
    ("9호선", ("9호선",)),
    ("신분당선", ("신분당선",)),
    ("수인분당선", ("분당선", "수인선")),
    ("경의중앙선", ("경의선", "중앙선", "용산선", "경의본선")),
    ("경춘선", ("경춘선",)),
    ("공항철도", ("인천국제공항선",)),
    ("경강선", ("경강선",)),
    ("서해선", ("서해선",)),
    ("인천 1호선", ("인천 도시철도 1호선",)),
    ("인천 2호선", ("인천 도시철도 2호선",)),
    ("GTX-A", ("수도권광역급행철도에이선",)),
    ("경전철", ("우이신설선", "신림선", "김포 골드라인", "의정부경전철", "용인경전철")),
)
# 위 묶음에 없는 운영 선로(고속선·화물선·이름 없는 선 등)가 들어가는 묶음
OTHER_EXISTING_LINE: Final[str] = "기타 철도"

_EXISTING_BY_OSM_NAME: Final[dict[str, str]] = {
    osm_name: label for label, osm_names in EXISTING_LINE_GROUPS for osm_name in osm_names
}

# 신규(공사·계획) way 의 OSM name → 화면 이름.
# GTX 는 한글 풀이 이름을 줄이고, 기존 노선 이름 그대로 적힌 신규 구간은 "연장" 을 붙인다.
_NEW_LINE_RENAMES: Final[dict[str, str]] = {
    "수도권광역급행철도에이선": "GTX-A",
    "수도권광역급행철도비선": "GTX-B",
    "수도권광역급행철도씨선": "GTX-C",
    "서울 지하철 7호선 도봉산옥정선": "도봉산옥정선",
    "서울 경전철 동북선": "동북선",
    "위례선 지선": "위례선",
    "서울 지하철 7호선": "7호선 연장",
    "9호선": "9호선 연장",
    "신분당선": "신분당선 연장",
    "수도권 전철 1호선 동탄 연장": "1호선 동탄 연장",
    "서울 지하철 8호선 의정부 연장안": "8호선 의정부 연장",
    "경강선": "경강선 연장",
    "서해선": "서해선 연장",
    "별내선": "별내선 연장",
}
# 역 이름이 붙은 공사·계획 way (승강장 등) — 노선이 아니다
_NEW_STATION_NAMED_WAYS: Final[frozenset[str]] = frozenset({"풍양", "탑석"})
# 차량기지로 들어가는 선
_DEPOT_SUFFIX: Final[str] = "기지선"
_STATION_SUFFIX: Final[str] = "역"


def existing_line_name(osm_name: str | None) -> str:
    """운영 선로 way 의 OSM 이름을 운영 노선 묶음 이름으로 바꾼다.

    Args:
        osm_name: way 의 name 태그. 없으면 None.

    Returns:
        EXISTING_LINE_GROUPS 의 화면 이름. 어느 묶음에도 없거나 이름이 없으면
        OTHER_EXISTING_LINE.
    """
    if osm_name is None:
        return OTHER_EXISTING_LINE
    return _EXISTING_BY_OSM_NAME.get(osm_name.strip(), OTHER_EXISTING_LINE)


def new_line_name(osm_name: str | None) -> str | None:
    """공사·계획 way 의 OSM 이름을 신규 노선 이름으로 바꾼다.

    Args:
        osm_name: way 의 name 태그. 없으면 None.

    Returns:
        신규 노선 이름. 노선으로 치지 않는 way 는 None — 이름이 없거나 비었을 때,
        차량기지선("…기지선")일 때, 역 이름이 붙은 way("…역" 또는 알려진 역 이름)일 때.
    """
    if osm_name is None:
        return None
    name = osm_name.strip()
    if not name:
        return None
    if name.endswith((_DEPOT_SUFFIX, _STATION_SUFFIX)) or name in _NEW_STATION_NAMED_WAYS:
        return None
    return _NEW_LINE_RENAMES.get(name, name)
