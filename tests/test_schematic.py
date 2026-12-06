"""도식 노선도 파이프라인 테스트 — 가짜 입력(메모리 안)만 쓴다."""

from __future__ import annotations

from typing import Any

import pytest

from pipeline.export import dumps_stable
from pipeline.schema import Station
from pipeline.schematic import (
    build_schematic,
    norm_name,
    place,
    project,
    validate_schematic,
)

# 세 노선짜리 가짜 lines.json. 구간 id 는 파일 전체에서 유일하다.
LINES_DOC: dict[str, Any] = {
    "as_of": "2026-11-28",
    "lines": [
        {
            "id": "line-a",
            "name": "가선",
            "sections": [
                {
                    "id": "a-1",
                    "from": "알파",
                    "to": "감마",
                    "nearby_stations": [
                        {"station": "감마", "lines": ["가선"]},
                        {"station": "베타", "lines": ["나선"]},
                    ],
                },
                {"id": "a-2", "from": "알파", "to": "알파", "nearby_stations": []},
            ],
        },
        {
            "id": "line-b",
            "name": "나선",
            "sections": [
                {
                    "id": "b-1",
                    "from": "베타(본선)",
                    "to": "외곽역",
                    "nearby_stations": [],
                },
            ],
        },
    ],
}

# 위도 37.5~37.6, 경도 126.99 — 모두 경계 안, x 는 0 으로 같고 y 만 다르다.
STATIONS: list[Station] = [
    Station("알파", 37.50, 126.99, ("경부선",)),
    Station("베타", 37.51, 126.99, ("수인분당선",)),
    Station("감마", 37.58, 126.99, ("9호선2~3단계",)),
    Station("델타", 37.57, 126.99, ("가선",)),
]

HINTS: dict[str, Any] = {
    "approx": {"외곽": [38.20, 126.99]},
    "aliases": {"베타": "베타"},
    "positions": {},
}


def _fixture_doc() -> dict[str, Any]:
    """테스트용 정상 출력 한 벌을 만든다."""
    return build_schematic(LINES_DOC, STATIONS, HINTS)


def test_schematic_norm_name_strips_parens_and_station_suffix() -> None:
    assert norm_name("다솔역(가상대입구)", {}) == "다솔"
    assert norm_name(" 나루 역 ", {}) == "나루"
    assert norm_name("망포역·병점역", {}) == "망포역·병점"
    assert norm_name("역", {}) == "역"


def test_schematic_norm_name_applies_alias() -> None:
    aliases = {"방교동": "방교동·차량기지"}
    assert norm_name("방교동", aliases) == "방교동·차량기지"
    assert norm_name("방교동역", aliases) == "방교동·차량기지"
    assert norm_name("다른역", aliases) == "다른"


def test_schematic_outside_flag_and_direction_label() -> None:
    inside_x, inside_y, inside_outside = project(37.55, 126.99)
    assert inside_outside is False
    assert isinstance(inside_x, float) and isinstance(inside_y, float)

    _, _, outside = project(38.20, 126.99)
    assert outside is True

    doc = build_schematic(
        {"lines": [{"id": "l", "name": "가선", "sections": [
            {"id": "s", "from": "외곽", "to": "알파", "nearby_stations": []}]}]},
        STATIONS,
        {"approx": {"외곽": [38.20, 126.99]}, "aliases": {}, "positions": {}},
    )
    outer = next(n for n in doc["nodes"] if n["id"] == "외곽")
    assert outer["outside"] is True
    assert outer["label"] == "외곽 방면"


def test_schematic_collision_goes_to_free_neighbour() -> None:
    taken = {(0, 0)}
    gx, gy = place(0.0, 0.0, taken)
    assert (gx, gy) != (0, 0)
    assert max(abs(gx), abs(gy)) == 1

    # 두 역이 같은 좌표에 있으면 두 번째는 옆 칸으로 간다
    doc = build_schematic(
        {"lines": LINES_DOC["lines"][:1]},
        [Station("알파", 37.55, 126.99, ()), Station("감마", 37.55, 126.99, ())],
        {"approx": {}, "aliases": {}, "positions": {}},
    )
    cells = [(n["gx"], n["gy"]) for n in doc["nodes"]]
    assert len(cells) == len(set(cells))


def test_schematic_manual_position_overrides() -> None:
    hints = {"approx": {}, "aliases": {}, "positions": {"알파": [5, -3]}}
    doc = build_schematic(
        {"lines": [{"id": "l", "name": "가선", "sections": [
            {"id": "s", "from": "알파", "to": "감마", "nearby_stations": []}]}]},
        STATIONS,
        hints,
    )
    alpha = next(n for n in doc["nodes"] if n["id"] == "알파")
    assert (alpha["gx"], alpha["gy"]) == (5, -3)
    gamma = next(n for n in doc["nodes"] if n["id"] == "감마")
    assert (gamma["gx"], gamma["gy"]) != (5, -3)


def test_schematic_meet_nodes_ordered_along_section() -> None:
    doc = _fixture_doc()
    section = next(s for s in doc["sections"] if s["section_id"] == "a-1")
    # 알파(남) → 감마(북). 델타는 감마 쪽에 가깝고 베타는 알파 쪽에 가깝다.
    # 입력 순서를 일부러 뒤집어 두었다 — 경로는 from → to 순서여야 한다.
    assert section["path"][0] == "알파"
    assert section["path"][-1] == "감마"
    assert section["path"] == ["알파", "베타", "감마"]


def test_schematic_same_endpoint_section_has_one_element_path() -> None:
    doc = _fixture_doc()
    section = next(s for s in doc["sections"] if s["section_id"] == "a-2")
    assert section["path"] == ["알파"]


def test_schematic_unplaceable_endpoint_raises() -> None:
    lines_doc = {"lines": [{"id": "l", "name": "가선", "sections": [
        {"id": "bad-1", "from": "없는역", "to": "알파", "nearby_stations": []}]}]}
    with pytest.raises(ValueError, match="bad-1"):
        build_schematic(lines_doc, STATIONS, {"approx": {}, "aliases": {}, "positions": {}})


def test_schematic_station_line_names_use_display_names() -> None:
    doc = build_schematic(
        {"lines": [{"id": "l", "name": "가선", "sections": [
            {"id": "s", "from": "알파", "to": "알파", "nearby_stations": []}]}]},
        [Station("알파", 37.50, 126.99, ("경부선", "모름선"))],
        {"approx": {}, "aliases": {}, "positions": {}},
    )
    alpha = next(n for n in doc["nodes"] if n["id"] == "알파")
    assert alpha["lines"] == ["1호선", "모름선"]


def test_schematic_validate_clean_output_has_no_problems() -> None:
    assert validate_schematic(_fixture_doc(), LINES_DOC) == []


def test_schematic_validate_catches_unknown_node_in_path() -> None:
    doc = _fixture_doc()
    doc["sections"][0]["path"].append("유령역")
    problems = validate_schematic(doc, LINES_DOC)
    assert any("유령역" in p for p in problems)


def test_schematic_validate_catches_duplicate_grid_cell() -> None:
    doc = _fixture_doc()
    doc["nodes"][1]["gx"] = doc["nodes"][0]["gx"]
    doc["nodes"][1]["gy"] = doc["nodes"][0]["gy"]
    problems = validate_schematic(doc, LINES_DOC)
    assert any("격자" in p for p in problems)


def test_schematic_validate_catches_missing_section() -> None:
    doc = _fixture_doc()
    doc["sections"] = [s for s in doc["sections"] if s["section_id"] != "b-1"]
    problems = validate_schematic(doc, LINES_DOC)
    assert any("b-1" in p and "없" in p for p in problems)


def test_schematic_validate_catches_duplicated_section() -> None:
    doc = _fixture_doc()
    doc["sections"].append(dict(doc["sections"][0]))
    problems = validate_schematic(doc, LINES_DOC)
    assert any("a-1" in p and "중복" in p for p in problems)


def test_schematic_validate_catches_bad_kind() -> None:
    doc = _fixture_doc()
    doc["nodes"][0]["kind"] = "stop"
    problems = validate_schematic(doc, LINES_DOC)
    assert any("kind" in p for p in problems)


def test_schematic_output_is_deterministic() -> None:
    first = dumps_stable(build_schematic(LINES_DOC, STATIONS, HINTS))
    second = dumps_stable(build_schematic(LINES_DOC, STATIONS, HINTS))
    assert first == second


def test_schematic_meet_nodes_keep_line_order_on_curved_section() -> None:
    # 굽은 노선: 선형을 따라간 순서(하나 → 둘 → 셋)가 격자 투영 순서(하나 → 셋 → 둘)와 다르다
    stations = [
        *STATIONS,
        Station("하나", 37.52, 126.99, ("나선",)),
        Station("둘", 37.53, 126.99, ("나선",)),
        Station("셋", 37.54, 126.99, ("나선",)),
    ]
    positions = {"알파": [0, 0], "감마": [0, 10], "하나": [3, 2], "둘": [3, 6], "셋": [3, 4]}

    def path_for(order: list[str]) -> list[str]:
        doc = build_schematic(
            {"lines": [{"id": "l", "name": "가선", "sections": [
                {"id": "s", "from": "알파", "to": "감마", "nearby_stations": [
                    {"station": name, "lines": ["나선"]} for name in order]}]}]},
            stations,
            {"approx": {}, "aliases": {}, "positions": positions},
        )
        return list(doc["sections"][0]["path"])

    assert path_for(["하나", "둘", "셋"]) == ["알파", "하나", "둘", "셋", "감마"]
    # 목록이 to 쪽에서 시작하면 통째로 뒤집는다
    assert path_for(["셋", "둘", "하나"]) == ["알파", "하나", "둘", "셋", "감마"]


def test_schematic_norm_name_whole_name_alias_wins() -> None:
    aliases = {"다솔(남부)": "다솔 남부"}
    assert norm_name("다솔(남부)", aliases) == "다솔 남부"
    assert norm_name("다솔(북부)", aliases) == "다솔"


def test_schematic_undecided_stop_gets_own_node_not_station_node() -> None:
    # 위치 미정 경유지는 운영 역 노드(감마)를 쓰지 않고 노선도 이름의 따로 된 노드가 된다.
    # 같은 운영 역을 지나는 다른 구간(a-1)은 원래 노드를 그대로 쓴다.
    lines_doc = {
        "as_of": "2026-11-28",
        "lines": [
            *LINES_DOC["lines"],
            {
                "id": "line-c",
                "name": "다선",
                "sections": [
                    {
                        "id": "c-1",
                        "from": "알파",
                        "to": "델타",
                        "nearby_stations": [
                            {
                                "station": "감마",
                                "lines": ["가선"],
                                "position": "undecided",
                                "plan_name": "감마들",
                            },
                        ],
                    }
                ],
            },
        ],
    }
    doc = build_schematic(lines_doc, STATIONS, HINTS)
    assert validate_schematic(doc, lines_doc) == []
    c1 = next(s for s in doc["sections"] if s["section_id"] == "c-1")
    a1 = next(s for s in doc["sections"] if s["section_id"] == "a-1")
    assert "감마" not in c1["path"]
    assert a1["path"][-1] == "감마"
    node = next(n for n in doc["nodes"] if n["id"] == c1["path"][1])
    assert node["label"] == "감마들"
    assert node["undecided"] is True
    assert node["lines"] == []
    gamma = next(n for n in doc["nodes"] if n["id"] == "감마")
    assert "undecided" not in gamma
