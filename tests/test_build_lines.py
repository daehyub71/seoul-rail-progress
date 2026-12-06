"""build_lines 테스트 — 대조 행을 lines.json·sections.geojson 으로 병합하는 규칙을 고정한다.

좌표는 가상 위치(위도 37, 경도 131)다. 위도 37 에서 경도 0.01도 = 888.04 m, 위도 0.001도 = 111.2 m.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from pipeline import lines_schema
from pipeline.build_lines import (
    DEFAULT_CONFIG,
    BuildConfig,
    BuildInputs,
    OsmLink,
    SplitPlan,
    build,
    load_rows,
    main,
)
from pipeline.schema import LatLon, Station

REPO = Path(__file__).resolve().parent.parent
CSV = REPO.parent / "basic_data2" / "station_coords_canonical.csv"

# 2026-11-28 병합에서 정한 구간 id (line1-ext-1 은 미확인으로 내려 빠졌다). 바뀌면 안 된다.
# 2026-12-04 5차 국가철도망 수립안: 서부권 광역급행철도 행(50)은 GTX-D 가 되어 gtx-d-1 로 바뀌었고,
# 75~87행이 추가됐다.
FROZEN_IDS: list[str] = [
    "gtx-a-1", "gtx-a-2", "gtx-a-3", "gtx-a-4", "gtx-b-1", "gtx-b-2", "gtx-c-1", "sinansan-1",
    "sinansan-2", "sinansan-3", "seohae-1", "seohae-2", "dongbuk-1", "wirye-1", "wirye-sinsa-1",
    "daejang-hongdae-1", "dongtan-indeogwon-1", "wolgot-pangyo-1", "line7-ext-1", "line7-ext-2",
    "line7-ext-3", "line7-ext-4", "line9-ext-1", "line9-ext-2", "sinbundang-ext-1",
    "sinbundang-ext-2", "sinbundang-ext-3", "sinbundang-ext-4", "line3-ext-1", "line8-ext-1",
    "line8-ext-2", "pangyo-opo-1", "goyang-eunpyeong-1", "seobu-1", "myeonmok-1", "nangok-1",
    "mokdong-1", "gangbuk-hoengdan-1", "incheon2-ext-1", "incheon2-ext-2", "incheon-loop3-1",
    "dongtan-tram-1", "dongtan-tram-2", "suwon1-1", "seongnam1-1", "seongnam2-1",
    "ui-sinseol-ext-1", "line5-ext-1", "incheon1-ext-1", "seobu-express-1",
    "wirye-gwacheon-1", "wirye-samdong-1",
    "yongmun-hongcheon-1", "suin-bundang-ext-1", "suseo-gwangju-1", "gyeonggang-ext-1",
    "poseung-pyeongtaek-1", "incheon-ktx-1", "suwon-ktx-1", "gyeongbu-hsr-quad-1",
    "gimpo-gold-hagun-ext-1", "dongbaek-sinbong-1", "deokjeong-okjeong-1", "gajwa-siksa-1",
    "daegok-goyang-siksa-1", "wolgot-baegot-1", "yongin-everline-gwanggyo-ext-1",
    "yonghyeon-seochang-1", "songdo-tram-1", "bupyeong-yeonanbudu-1", "yeongjong-tram-1",
    "gajwa-songdo-1", "pyeongtaek-bubal-1", "dongtan-cheongju-airport-1",
    "gtx-d-1", "gtx-d-2", "gtx-d-3", "gtx-d-4", "gtx-d-5", "gtx-e-1", "gtx-f-1",
    "gtx-f-2", "gyeonggi-nambu-1", "suseo-hsr-quad-1", "gyeongbu-triple-1", "gyeonggang-quad-1",
    "gyeongwon-elec-1",
]  # fmt: skip

P0: LatLon = (37.0, 131.0)
P2: LatLon = (37.0, 131.02)
P4: LatLon = (37.0, 131.04)
UP: list[LatLon] = [P0, P2, P4]
DOWN: list[LatLon] = [(37.0001, 131.04), (37.0001, 131.02), (37.0001, 131.0)]

STATIONS: list[Station] = [
    Station("가람", 37.0, 131.0),
    Station("나루", 37.0002, 131.02),
    Station("다솔", 37.0, 131.04),
    Station("먼곳", 37.2, 131.0),
]
OPERATING: list[Station] = [
    Station("나루", 37.0005, 131.02, ("기존1호선",)),
    Station("나루역(가상대)", 37.0006, 131.02, ("기존2호선", "기존1호선")),
    Station("새터", 37.01, 131.03, ("기존3호선",)),
]


def _row(n: int, line: str, frm: str, to: str, **over: object) -> dict[str, Any]:
    base: dict[str, Any] = {
        "row": n,
        "line": line,
        "from": frm,
        "to": to,
        "kind": "광역철도",
        "stage": 5,
        "stage_basis": "가상 근거",
        "target_open": "2029",
        "sources": [{"title": "가상 고시", "url": "https://example.org/a"}],
        "as_of": "2026-11",
        "verified": True,
        "changed": "",
        "note": "",
    }
    base.update(over)
    return base


def _osm(*features: tuple[str, str, list[list[LatLon]]]) -> dict[str, Any]:
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"name": name, "osm_kind": kind, "osm_opening_date": None},
                "geometry": {
                    "type": "MultiLineString",
                    "coordinates": [[[lon, lat] for lat, lon in line] for line in lines],
                },
            }
            for name, kind, lines in features
        ],
    }


def _config(
    links: dict[int, OsmLink] | None = None,
    plans: tuple[SplitPlan, ...] = (),
) -> BuildConfig:
    return BuildConfig(slugs={"가상선": "line-a", "나선": "line-b"}, links=links or {}, plans=plans)


def _inputs(
    rows: list[dict[str, Any]],
    osm: dict[str, Any] | None = None,
    videos: dict[str, list[dict[str, Any]]] | None = None,
) -> BuildInputs:
    return BuildInputs(
        rows=rows,
        osm=osm if osm is not None else _osm(("가상선", "construction", [UP, DOWN])),
        stations=STATIONS,
        operating=OPERATING,
        videos=videos or {},
        as_of="2026-11-28",
    )


def _sections(doc: dict[str, Any]) -> list[dict[str, Any]]:
    return [s for line in doc["lines"] for s in line["sections"]]


NAME_LINK = OsmLink(line="가상선", osm_name="가상선", evidence="name")


# ---------------------------------------------------------------- id·미확인


def test_build_lines_ids_keep_numbers_of_unverified_rows() -> None:
    rows = [
        _row(0, "가상선", "가람역", "나루역"),
        _row(1, "가상선", "나루역", "다솔역", verified=False),
        _row(2, "가상선", "다솔역", "먼곳역"),
        _row(3, "나선", "가", "나"),
    ]
    result = build(_inputs(rows), _config())
    assert [s["id"] for s in _sections(result.doc)] == ["line-a-1", "line-a-3", "line-b-1"]
    assert [line["id"] for line in result.doc["lines"]] == ["line-a", "line-b"]
    assert "line-a-2" in result.unverified_md
    assert "1번 — 가상선 나루역~다솔역" in result.unverified_md
    assert "확인하지 못한 행: 1" in result.unverified_md


def test_build_lines_section_copies_verified_values_only() -> None:
    result = build(_inputs([_row(0, "가상선", "가람역", "다솔역", target_open=None)]), _config())
    section = _sections(result.doc)[0]
    assert section["from"] == "가람역"
    assert section["target_open"] is None
    assert section["research_row"] == 0
    assert section["sources"] == [{"title": "가상 고시", "url": "https://example.org/a"}]
    # 단계 근거 문장은 싣지 않는다 (공정률 숫자가 섞여 있다)
    assert "stage_basis" not in section
    assert result.doc["as_of"] == "2026-11-28"


def test_build_lines_unknown_line_name_raises() -> None:
    with pytest.raises(ValueError, match="다른선"):
        build(_inputs([_row(0, "다른선", "가", "나")]), _config())


def test_build_lines_rows_must_be_contiguous() -> None:
    with pytest.raises(ValueError, match="행 번호"):
        build(_inputs([_row(0, "가상선", "가", "나"), _row(2, "가상선", "나", "다")]), _config())


# ---------------------------------------------------------------- 영상


def test_build_lines_videos_merged_by_line_id() -> None:
    video = {"title": "t", "channel": "c", "url": "https://youtu.be/x", "published": "2026-11-01"}
    result = build(
        _inputs(
            [_row(0, "가상선", "가", "나"), _row(1, "나선", "가", "나")], videos={"line-b": [video]}
        ),
        _config(),
    )
    assert result.doc["lines"][0]["videos"] == []
    assert result.doc["lines"][1]["videos"] == [video]


def test_build_lines_videos_with_progress_figure_in_title_are_dropped() -> None:
    keep = {
        "title": "가상선 현장",
        "channel": "c",
        "url": "https://youtu.be/x",
        "published": "2026-11-01",
    }
    drop = {
        "title": "가상선 공정률 75% 돌파",
        "channel": "c",
        "url": "https://youtu.be/y",
        "published": "2026-11-02",
    }
    result = build(
        _inputs([_row(0, "가상선", "가", "나")], videos={"line-a": [keep, drop]}), _config()
    )
    assert result.doc["lines"][0]["videos"] == [keep]


def test_build_lines_videos_unknown_line_id_raises() -> None:
    with pytest.raises(ValueError, match="line-z"):
        build(_inputs([_row(0, "가상선", "가", "나")], videos={"line-z": []}), _config())


# ---------------------------------------------------------------- 선형


def test_build_lines_unlinked_section_has_no_geometry() -> None:
    result = build(_inputs([_row(0, "가상선", "가람역", "다솔역")]), _config())
    section = _sections(result.doc)[0]
    assert section["geometry_kind"] == "none"
    assert "osm_name" not in section
    assert section["nearby_stations"] == []
    assert result.sections["features"] == []


def test_build_lines_single_section_takes_whole_line_one_direction() -> None:
    result = build(_inputs([_row(0, "가상선", "가람역", "다솔역")]), _config({0: NAME_LINK}))
    section = _sections(result.doc)[0]
    assert section["geometry_kind"] == "osm"
    assert section["osm_name"] == "가상선"
    assert result.sections["features"] == [
        {
            "type": "Feature",
            "properties": {"line_id": "line-a", "section_id": "line-a-1", "geometry_kind": "osm"},
            "geometry": {
                "type": "MultiLineString",
                # 상·하행 가운데 한 선만
                "coordinates": [[[131.0, 37.0], [131.02, 37.0], [131.04, 37.0]]],
            },
        }
    ]


def test_build_lines_section_not_covered_by_line_gets_none() -> None:
    # 종점 역이 선에서 22 km 떨어져 있다 — 이 OSM 선은 그 구간을 덮지 않는다
    result = build(_inputs([_row(0, "가상선", "가람역", "먼곳역")]), _config({0: NAME_LINK}))
    section = _sections(result.doc)[0]
    assert section["geometry_kind"] == "none"
    assert "osm_name" not in section
    assert result.sections["features"] == []
    assert any("line-a-1" in line and "먼곳역" in line for line in result.report)


def test_build_lines_unresolved_end_names_do_not_demote() -> None:
    # "역" 으로 끝나지 않는 지명은 좌표를 찾지 않는다 — 확인 못 함으로 보고만 한다
    result = build(_inputs([_row(0, "가상선", "가람지구", "다솔")]), _config({0: NAME_LINK}))
    assert _sections(result.doc)[0]["geometry_kind"] == "osm"


def test_build_lines_two_sections_split_at_boundary_station() -> None:
    links = {0: NAME_LINK, 1: NAME_LINK}
    plan = SplitPlan(osm_name="가상선", start="다솔역", cuts=("나루역",), rows=(1, 0))
    rows = [_row(0, "가상선", "가람역", "나루역"), _row(1, "가상선", "나루역", "다솔역")]
    result = build(_inputs(rows), _config(links, (plan,)))
    assert [s["geometry_kind"] for s in _sections(result.doc)] == ["osm", "osm"]
    by_id = {f["properties"]["section_id"]: f for f in result.sections["features"]}
    # 시작 역(다솔) 쪽이 앞 조각이 되도록 선을 뒤집어 자른다
    assert by_id["line-a-2"]["geometry"]["coordinates"] == [[[131.04, 37.0], [131.02, 37.0]]]
    assert by_id["line-a-1"]["geometry"]["coordinates"] == [[[131.02, 37.0], [131.0, 37.0]]]


def test_build_lines_one_row_can_take_two_pieces() -> None:
    # 가운데 토막만 다른 구간인 경우 (GTX-B 민자·재정 구간 모양)
    stations = [*STATIONS, Station("마루", 37.0, 131.03)]
    links = {0: NAME_LINK, 1: NAME_LINK}
    plan = SplitPlan(osm_name="가상선", start="가람역", cuts=("나루역", "마루역"), rows=(0, 1, 0))
    rows = [_row(0, "가상선", "가람역", "다솔역"), _row(1, "가상선", "나루역", "마루역")]
    inputs = _inputs(rows)
    result = build(
        BuildInputs(inputs.rows, inputs.osm, stations, OPERATING, {}, "2026-11-28"),
        _config(links, (plan,)),
    )
    by_id = {f["properties"]["section_id"]: f for f in result.sections["features"]}
    assert by_id["line-a-1"]["geometry"]["coordinates"] == [
        [[131.0, 37.0], [131.02, 37.0]],
        [[131.03, 37.0], [131.04, 37.0]],
    ]
    assert by_id["line-a-2"]["geometry"]["coordinates"] == [[[131.02, 37.0], [131.03, 37.0]]]


def test_build_lines_boundary_not_found_shares_line() -> None:
    links = {0: NAME_LINK, 1: NAME_LINK}
    plan = SplitPlan(osm_name="가상선", start="가람역", cuts=("없는역",), rows=(0, 1))
    rows = [_row(0, "가상선", "가람역", "없는역"), _row(1, "가상선", "없는역", "다솔역")]
    result = build(_inputs(rows), _config(links, (plan,)))
    sections = _sections(result.doc)
    assert [s["geometry_kind"] for s in sections] == ["osm-line", "osm-line"]
    assert [s["osm_name"] for s in sections] == ["가상선", "가상선"]
    assert [f["properties"] for f in result.sections["features"]] == [
        {
            "line_id": "line-a",
            "section_id": None,
            "section_ids": ["line-a-1", "line-a-2"],
            "geometry_kind": "osm-line",
        }
    ]
    assert any("없는역" in line for line in result.report)


def test_build_lines_boundary_too_far_from_line_shares_line() -> None:
    # 경계 역이 선에서 300 m 넘게 떨어져 있으면 자르지 않는다
    stations = [*STATIONS, Station("마루", 37.004, 131.03)]
    links = {0: NAME_LINK, 1: NAME_LINK}
    plan = SplitPlan(osm_name="가상선", start="가람역", cuts=("마루역",), rows=(0, 1))
    rows = [_row(0, "가상선", "가람역", "마루역"), _row(1, "가상선", "마루역", "다솔역")]
    result = build(
        BuildInputs(rows, _inputs(rows).osm, stations, OPERATING, {}, "2026-11-28"),
        _config(links, (plan,)),
    )
    assert [s["geometry_kind"] for s in _sections(result.doc)] == ["osm-line", "osm-line"]


def test_build_lines_two_sections_without_plan_share_line() -> None:
    links = {0: NAME_LINK, 1: NAME_LINK}
    rows = [_row(0, "가상선", "가람역", "나루역"), _row(1, "가상선", "나루역", "다솔역")]
    result = build(_inputs(rows), _config(links))
    assert [s["geometry_kind"] for s in _sections(result.doc)] == ["osm-line", "osm-line"]


def test_build_lines_link_osm_kind_filter() -> None:
    osm = _osm(
        ("가상선", "construction", [[P0, P2]]),
        ("가상선", "proposed", [[P2, P4]]),
    )
    links = {
        0: OsmLink(line="가상선", osm_name="가상선", evidence="name", osm_kinds=("construction",)),
        1: OsmLink(line="가상선", osm_name="가상선", evidence="name", osm_kinds=("proposed",)),
    }
    rows = [_row(0, "가상선", "가람역", "나루역"), _row(1, "가상선", "나루역", "다솔역")]
    result = build(_inputs(rows, osm), _config(links))
    by_id = {f["properties"]["section_id"]: f for f in result.sections["features"]}
    assert by_id["line-a-1"]["geometry"]["coordinates"] == [[[131.0, 37.0], [131.02, 37.0]]]
    assert by_id["line-a-2"]["geometry"]["coordinates"] == [[[131.02, 37.0], [131.04, 37.0]]]


# ---------------------------------------------------------------- 일부만 덮는 선형 (osm-partial)

PARTIAL_LINK = OsmLink(line="가상선", osm_name="가상선", evidence="name", partial=True)


def test_build_lines_partial_link_one_end_far_gets_osm_partial() -> None:
    # 종점 역이 선에서 22 km — 일부만 덮는다고 표에 적은 대응은 있는 선형만 내보낸다
    result = build(_inputs([_row(0, "가상선", "가람역", "먼곳역")]), _config({0: PARTIAL_LINK}))
    section = _sections(result.doc)[0]
    assert section["geometry_kind"] == "osm-partial"
    assert section["osm_name"] == "가상선"
    assert section["nearby_stations"] == [{"station": "나루", "lines": ["기존1호선", "기존2호선"]}]
    assert result.sections["features"] == [
        {
            "type": "Feature",
            "properties": {
                "line_id": "line-a",
                "section_id": "line-a-1",
                "geometry_kind": "osm-partial",
            },
            "geometry": {
                "type": "MultiLineString",
                "coordinates": [[[131.0, 37.0], [131.02, 37.0], [131.04, 37.0]]],
            },
        }
    ]
    assert any(
        line.startswith("osm-partial") and "line-a-1" in line and "먼곳역" in line
        for line in result.report
    )
    assert lines_schema.validate(result.doc) == []
    assert lines_schema.validate_section_features(result.doc, result.sections) == []


def test_build_lines_partial_link_both_ends_far_gets_osm_partial() -> None:
    # 선이 구간 안쪽 일부일 때 — 시·종점이 둘 다 멀다
    stations = [*STATIONS, Station("더먼곳", 36.8, 131.0)]
    rows = [_row(0, "가상선", "먼곳역", "더먼곳역")]
    result = build(
        BuildInputs(rows, _inputs(rows).osm, stations, OPERATING, {}, "2026-11-28"),
        _config({0: PARTIAL_LINK}),
    )
    assert _sections(result.doc)[0]["geometry_kind"] == "osm-partial"


def test_build_lines_partial_link_both_ends_near_stays_osm() -> None:
    result = build(_inputs([_row(0, "가상선", "가람역", "다솔역")]), _config({0: PARTIAL_LINK}))
    assert _sections(result.doc)[0]["geometry_kind"] == "osm"
    assert result.sections["features"][0]["properties"]["geometry_kind"] == "osm"


def test_build_lines_partial_piece_of_split_line() -> None:
    # GTX-B 모양: 한 행은 선 밖까지 이어지는 구간(일부만), 가운데 토막은 다른 구간(전부)
    stations = [*STATIONS, Station("마루", 37.0, 131.03)]
    links = {0: PARTIAL_LINK, 1: NAME_LINK}
    plan = SplitPlan(osm_name="가상선", start="가람역", cuts=("나루역", "마루역"), rows=(0, 1, 0))
    rows = [_row(0, "가상선", "가람역", "먼곳역"), _row(1, "가상선", "나루역", "마루역")]
    result = build(
        BuildInputs(rows, _inputs(rows).osm, stations, OPERATING, {}, "2026-11-28"),
        _config(links, (plan,)),
    )
    assert [s["geometry_kind"] for s in _sections(result.doc)] == ["osm-partial", "osm"]
    by_id = {f["properties"]["section_id"]: f for f in result.sections["features"]}
    assert by_id["line-a-1"]["geometry"]["coordinates"] == [
        [[131.0, 37.0], [131.02, 37.0]],
        [[131.03, 37.0], [131.04, 37.0]],
    ]
    assert by_id["line-a-2"]["geometry"]["coordinates"] == [[[131.02, 37.0], [131.03, 37.0]]]


def test_build_lines_split_plan_can_leave_a_piece_unassigned() -> None:
    # rows 의 None 은 어느 구간에도 주지 않는 토막이다
    stations = [*STATIONS, Station("마루", 37.0, 131.03)]
    links = {0: PARTIAL_LINK, 1: NAME_LINK}
    plan = SplitPlan(
        osm_name="가상선", start="가람역", cuts=("나루역", "마루역"), rows=(0, 1, None)
    )
    rows = [_row(0, "가상선", "가람역", "먼곳역"), _row(1, "가상선", "나루역", "마루역")]
    result = build(
        BuildInputs(rows, _inputs(rows).osm, stations, OPERATING, {}, "2026-11-28"),
        _config(links, (plan,)),
    )
    by_id = {f["properties"]["section_id"]: f for f in result.sections["features"]}
    assert by_id["line-a-1"]["geometry"]["coordinates"] == [[[131.0, 37.0], [131.02, 37.0]]]


# ---------------------------------------------------------------- 실제 선형이 아닌 OSM 선


def test_build_lines_long_two_point_line_is_not_geometry() -> None:
    # 점 2개로 7.1 km 를 이은 직선은 선형이 아니라 표시일 뿐이다
    osm = _osm(("가상선", "proposed", [[P0, (37.0, 131.08)]]))
    result = build(_inputs([_row(0, "가상선", "가람지구", "다솔")], osm), _config({0: NAME_LINK}))
    section = _sections(result.doc)[0]
    assert section["geometry_kind"] == "none"
    assert "osm_name" not in section
    assert section["nearby_stations"] == []
    assert result.sections["features"] == []
    assert any(line.startswith("none") and "line-a-1" in line for line in result.report)


def test_build_lines_short_two_point_line_is_kept() -> None:
    # 점이 2개여도 짧으면(1.8 km) 그대로 쓴다
    osm = _osm(("가상선", "proposed", [[P0, P2]]))
    result = build(_inputs([_row(0, "가상선", "가람지구", "나루")], osm), _config({0: NAME_LINK}))
    assert _sections(result.doc)[0]["geometry_kind"] == "osm"


def test_build_lines_straight_line_dropped_but_real_line_kept() -> None:
    far_line: list[LatLon] = [(37.1, 131.0), (37.1, 131.08)]
    osm = _osm(("가상선", "proposed", [UP, far_line]))
    result = build(_inputs([_row(0, "가상선", "가람역", "다솔역")], osm), _config({0: NAME_LINK}))
    assert _sections(result.doc)[0]["geometry_kind"] == "osm"
    assert result.sections["features"][0]["geometry"]["coordinates"] == [
        [[131.0, 37.0], [131.02, 37.0], [131.04, 37.0]]
    ]
    assert any("실제 선형" in line for line in result.report)


# ---------------------------------------------------------------- 역 하나짜리 구간 (point)

NEW_STATIONS: list[Station] = [Station("나루", 37.0003, 131.0201), Station("마루", 37.0, 131.03)]
OSM_EXISTING: list[Station] = [Station("나루", 37.0005, 131.02), Station("다솔", 37.0, 131.04)]


def _point_inputs(rows: list[dict[str, Any]], *groups: list[Station]) -> BuildInputs:
    base = _inputs(rows)
    return BuildInputs(
        base.rows, base.osm, STATIONS, OPERATING, {}, "2026-11-28", point_stations=groups
    )


def test_build_lines_single_station_section_becomes_point() -> None:
    rows = [_row(0, "가상선", "나루역", "나루역")]
    result = build(_point_inputs(rows, NEW_STATIONS, OSM_EXISTING), _config())
    section = _sections(result.doc)[0]
    assert section["geometry_kind"] == "point"
    assert "osm_name" not in section
    assert section["nearby_stations"] == []
    # 신규 역 좌표가 운영 역보다 먼저다
    assert result.sections["features"] == [
        {
            "type": "Feature",
            "properties": {"line_id": "line-a", "section_id": "line-a-1", "geometry_kind": "point"},
            "geometry": {"type": "Point", "coordinates": [131.0201, 37.0003]},
        }
    ]
    assert any(line.startswith("point") and "line-a-1" in line for line in result.report)
    assert lines_schema.validate(result.doc) == []
    assert lines_schema.validate_section_features(result.doc, result.sections) == []


def test_build_lines_point_falls_back_to_operating_station() -> None:
    rows = [_row(0, "가상선", "다솔역", "다솔역")]
    result = build(_point_inputs(rows, NEW_STATIONS, OSM_EXISTING), _config())
    assert result.sections["features"][0]["geometry"]["coordinates"] == [131.04, 37.0]


def test_build_lines_point_station_not_found_gets_none() -> None:
    rows = [_row(0, "가상선", "없는역", "없는역")]
    result = build(_point_inputs(rows, NEW_STATIONS, OSM_EXISTING), _config())
    assert _sections(result.doc)[0]["geometry_kind"] == "none"
    assert result.sections["features"] == []
    assert any("없는역" in line for line in result.report)


def test_build_lines_point_ambiguous_station_gets_none() -> None:
    # 같은 이름의 역이 둘이면 어느 것인지 가릴 근거가 없다
    twice = [*NEW_STATIONS, Station("나루", 37.3, 131.3)]
    rows = [_row(0, "가상선", "나루역", "나루역")]
    result = build(_point_inputs(rows, twice, OSM_EXISTING), _config())
    assert _sections(result.doc)[0]["geometry_kind"] == "none"


def test_build_lines_same_place_name_without_station_is_not_point() -> None:
    # 시·종점이 문서에 없어 같은 지명을 적은 구간(트램)은 역 하나짜리 구간이 아니다
    stations = [Station("가상국제도시", 37.0, 131.0)]
    rows = [_row(0, "가상선", "가상국제도시", "가상국제도시")]
    result = build(_point_inputs(rows, stations), _config())
    assert _sections(result.doc)[0]["geometry_kind"] == "none"
    assert result.sections["features"] == []


# ---------------------------------------------------------------- 대응 근거


def test_build_lines_link_line_name_must_match_row() -> None:
    # 대조 행 번호가 밀리면 대응표가 엉뚱한 행을 가리킨다 — 조용히 넘기지 않는다
    link = OsmLink(line="나선", osm_name="가상선", evidence="tag")
    with pytest.raises(ValueError, match="0번"):
        build(_inputs([_row(0, "가상선", "가람역", "다솔역")]), _config({0: link}))


def test_build_lines_name_evidence_requires_same_name() -> None:
    osm = _osm(("다른이름", "construction", [UP]))
    link = OsmLink(line="가상선", osm_name="다른이름", evidence="name")
    with pytest.raises(ValueError, match="이름"):
        build(_inputs([_row(0, "가상선", "가람역", "다솔역")], osm), _config({0: link}))


def test_build_lines_text_evidence_requires_phrase_in_row() -> None:
    osm = _osm(("별칭선", "construction", [UP]))
    link = OsmLink(line="가상선", osm_name="별칭선", evidence="text", phrase="별칭선")
    ok = _row(0, "가상선", "가람역", "다솔역", note="공식 이름은 별칭 선(가람~다솔)")
    assert _sections(build(_inputs([ok], osm), _config({0: link})).doc)[0]["osm_name"] == "별칭선"
    with pytest.raises(ValueError, match="별칭선"):
        build(_inputs([_row(0, "가상선", "가람역", "다솔역")], osm), _config({0: link}))


def test_build_lines_ends_evidence_requires_both_end_stations_near() -> None:
    osm = _osm(("연결선", "construction", [UP]))
    link = OsmLink(line="가상선", osm_name="연결선", evidence="ends")
    ok = build(_inputs([_row(0, "가상선", "가람역", "다솔역")], osm), _config({0: link}))
    assert _sections(ok.doc)[0]["geometry_kind"] == "osm"
    with pytest.raises(ValueError, match="시·종점"):
        build(_inputs([_row(0, "가상선", "가람역", "다솔")], osm), _config({0: link}))


def test_build_lines_link_to_missing_osm_name_raises() -> None:
    link = OsmLink(line="가상선", osm_name="없는선", evidence="tag")
    with pytest.raises(ValueError, match="없는선"):
        build(_inputs([_row(0, "가상선", "가람역", "다솔역")]), _config({0: link}))


# ---------------------------------------------------------------- 가까운 운영 역


def test_build_lines_nearby_stations_grouped_within_150m() -> None:
    result = build(_inputs([_row(0, "가상선", "가람역", "다솔역")]), _config({0: NAME_LINK}))
    # 나루 두 줄(56 m·67 m)은 한 역으로 묶이고, 새터(1.1 km)는 빠진다
    assert _sections(result.doc)[0]["nearby_stations"] == [
        {"station": "나루", "lines": ["기존1호선", "기존2호선"]}
    ]


def test_build_lines_shared_line_sections_have_no_nearby_stations() -> None:
    links = {0: NAME_LINK, 1: NAME_LINK}
    rows = [_row(0, "가상선", "가람역", "나루역"), _row(1, "가상선", "나루역", "다솔역")]
    result = build(_inputs(rows), _config(links))
    assert [s["nearby_stations"] for s in _sections(result.doc)] == [[], []]


# ---------------------------------------------------------------- 결과 검증·실행


def test_build_lines_result_passes_schema() -> None:
    links = {0: NAME_LINK, 1: NAME_LINK}
    plan = SplitPlan(osm_name="가상선", start="가람역", cuts=("나루역",), rows=(0, 1))
    rows = [
        _row(0, "가상선", "가람역", "나루역"),
        _row(1, "가상선", "나루역", "다솔역"),
        _row(2, "나선", "가", "나"),
    ]
    result = build(_inputs(rows), _config(links, (plan,)))
    assert lines_schema.validate(result.doc) == []
    assert lines_schema.validate_section_features(result.doc, result.sections) == []


def _write_root(root: Path, rows: list[dict[str, Any]]) -> None:
    (root / "research").mkdir(parents=True)
    (root / "public" / "data").mkdir(parents=True)
    (root / "research" / "verify-part-0.json").write_text(
        json.dumps(rows[:1], ensure_ascii=False), encoding="utf-8"
    )
    (root / "research" / "verify-part-1.json").write_text(
        json.dumps(rows[1:], ensure_ascii=False), encoding="utf-8"
    )
    (root / "public" / "data" / "new_osm.geojson").write_text(
        json.dumps(_osm(("GTX-A", "construction", [UP, DOWN])), ensure_ascii=False),
        encoding="utf-8",
    )
    (root / "public" / "data" / "stations.json").write_text(
        json.dumps(
            {
                "existing": [{"name": "서울역", "lat": 37.0, "lon": 131.0}],
                "new": [
                    {
                        "name": "수서",
                        "lat": 37.0,
                        "lon": 131.04,
                        "osm_kind": "construction",
                        "osm_opening_date": None,
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (root / "stations.csv").write_text(
        "station,line,lines,lat,lng\n나루,기존1호선,기존1호선·기존2호선,37.0005,131.02\n",
        encoding="utf-8",
    )


def _run(root: Path) -> int:
    return main(["--as-of", "2026-11-28", "--root", str(root), "--stations-csv", "stations.csv"])


def test_build_lines_main_writes_outputs_reproducibly(tmp_path: Path) -> None:
    rows = [
        _row(0, "GTX-A", "서울역", "수서역"),
        _row(1, "GTX-A", "삼성역", "삼성역", verified=False),
    ]
    _write_root(tmp_path, rows)
    assert _run(tmp_path) == 0
    names = [
        "data/lines.json",
        "public/data/lines.json",
        "public/data/sections.geojson",
        "research/unverified-2026-11-28.md",
    ]
    first = [hashlib.sha256((tmp_path / n).read_bytes()).hexdigest() for n in names]
    assert _run(tmp_path) == 0
    assert [hashlib.sha256((tmp_path / n).read_bytes()).hexdigest() for n in names] == first
    assert (tmp_path / names[0]).read_bytes() == (tmp_path / names[1]).read_bytes()
    doc = json.loads((tmp_path / names[0]).read_text(encoding="utf-8"))
    section = doc["lines"][0]["sections"][0]
    assert section["id"] == "gtx-a-1"
    assert section["geometry_kind"] == "osm"
    assert section["nearby_stations"] == [{"station": "나루", "lines": ["기존1호선", "기존2호선"]}]
    assert doc["lines"][0]["videos"] == []
    text = (tmp_path / names[2]).read_text(encoding="utf-8")
    assert text.endswith("\n")
    assert '"section_id":"gtx-a-1"' in text
    assert "gtx-a-2" in (tmp_path / names[3]).read_text(encoding="utf-8")


def test_build_lines_main_reads_youtube_file(tmp_path: Path) -> None:
    _write_root(tmp_path, [_row(0, "GTX-A", "서울역", "수서역"), _row(1, "GTX-B", "가", "나")])
    video = {"title": "t", "channel": "c", "url": "https://youtu.be/x", "published": "2026-11-01"}
    (tmp_path / "research" / "youtube-2026-11-28.json").write_text(
        json.dumps({"gtx-b": [video]}), encoding="utf-8"
    )
    assert _run(tmp_path) == 0
    doc = json.loads((tmp_path / "data" / "lines.json").read_text(encoding="utf-8"))
    assert [line["videos"] for line in doc["lines"]] == [[], [video]]


def test_build_lines_main_fails_without_writing_on_bad_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write_root(tmp_path, [_row(0, "GTX-A", "서울역", "수서역"), _row(1, "없는노선", "가", "나")])
    assert _run(tmp_path) == 1
    assert "없는노선" in capsys.readouterr().err
    assert not (tmp_path / "data" / "lines.json").exists()


def test_build_lines_load_rows_sorted(tmp_path: Path) -> None:
    _write_root(tmp_path, [_row(1, "GTX-A", "가", "나"), _row(0, "GTX-A", "나", "다")])
    assert [r["row"] for r in load_rows(tmp_path / "research")] == [0, 1]


# ---------------------------------------------------------------- 실제 데이터


@pytest.mark.skipif(not CSV.exists(), reason="운영 역 CSV(../basic_data2)가 없다")
def test_build_lines_real_data_keeps_ids_and_matches_committed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    doc = json.loads((REPO / "data" / "lines.json").read_text(encoding="utf-8"))
    assert [s["id"] for s in _sections(doc)] == FROZEN_IDS
    # 커밋한 산출물이 지금 코드·입력으로 만든 것과 바이트까지 같다
    out = tmp_path / "out"
    # 매일 갱신(daily_update.sh 5단계)과 같은 영상 입력(누적 파일 latest)으로 다시 만든다
    code = main(
        [
            "--as-of",
            doc["as_of"],
            "--youtube-date",
            "latest",
            "--root",
            str(REPO),
            "--out-root",
            str(out),
        ]
    )
    capsys.readouterr()
    assert code == 0
    for name in ("data/lines.json", "public/data/lines.json", "public/data/sections.geojson"):
        assert (out / name).read_bytes() == (REPO / name).read_bytes(), name


@pytest.mark.skipif(not CSV.exists(), reason="운영 역 CSV(../basic_data2)가 없다")
def test_build_lines_real_data_geometry_kinds() -> None:
    doc = json.loads((REPO / "data" / "lines.json").read_text(encoding="utf-8"))
    kinds = {s["id"]: s["geometry_kind"] for s in _sections(doc)}
    for section_id in ("gtx-b-1", "gtx-c-1", "wirye-1", "seohae-1"):
        assert kinds[section_id] == "osm-partial", section_id
    assert kinds["gtx-b-2"] == "osm"
    assert kinds["gtx-a-2"] == "point"
    assert kinds["gtx-a-3"] == "point"
    # 점 2개짜리 6.9 km 직선
    assert kinds["seohae-2"] == "none"
    # 시·종점이 문서에 없어 같은 지명을 적은 트램
    assert kinds["songdo-tram-1"] == "none"
    assert kinds["yeongjong-tram-1"] == "none"
    geojson = json.loads((REPO / "public/data/sections.geojson").read_text(encoding="utf-8"))
    types = {
        f["properties"]["section_id"]: f["geometry"]["type"]
        for f in geojson["features"]
        if f["properties"]["section_id"] is not None
    }
    assert types["gtx-a-2"] == "Point"
    assert types["gtx-a-3"] == "Point"
    assert types["gtx-b-1"] == "MultiLineString"


@pytest.mark.skipif(not CSV.exists(), reason="운영 역 CSV(../basic_data2)가 없다")
def test_build_lines_real_data_gtx_f_south_passes_suwon() -> None:
    # 국토부 제공 노선도(2026-12-04): GTX-F 2단계 남쪽은 오목천 – 수원 – 동탄 – 기흥 순이다.
    # 개략 선이 수원을 건너뛰어 지도에서 빠졌던 것을 고정한다(유튜브 댓글 지적, 2026-12-06).
    # 동탄은 운영 역 CSV 에 없어 nearby_stations 로는 볼 수 없다(꼭짓점으로만 지난다).
    doc = json.loads((REPO / "data" / "lines.json").read_text(encoding="utf-8"))
    section = next(s for s in _sections(doc) if s["id"] == "gtx-f-2")
    names = [n["station"] for n in section["nearby_stations"]]
    assert "수원" in names
    assert names.index("오목천") < names.index("수원") < names.index("기흥")


def test_build_lines_default_links_point_to_known_slugs() -> None:
    for row, link in DEFAULT_CONFIG.links.items():
        assert link.line in DEFAULT_CONFIG.slugs, row
    for plan in DEFAULT_CONFIG.plans:
        assert all(r in DEFAULT_CONFIG.links for r in plan.rows if r is not None), plan.osm_name
        assert len(plan.rows) == len(plan.cuts) + 1


def test_build_lines_youtube_date_defaults_to_as_of() -> None:
    from pipeline.build_lines import _parse_args

    args = _parse_args(["--as-of", "2026-11-28"])
    assert args.youtube_date is None
    args = _parse_args(["--as-of", "2026-11-28", "--youtube-date", "2026-11-29"])
    assert args.youtube_date == "2026-11-29"


# ---------------------------------------------------------------- 개략 선형(approx)·계획 상태


def _approx_row(
    n: int, line: str, frm: str, to: str, approx: list[list[list[float]]]
) -> dict[str, Any]:
    row = _row(n, line, frm, to)
    row["approx"] = approx
    row["plan_status"] = "draft"
    return row


def test_build_lines_approx_row_becomes_approx_multiline() -> None:
    # 대응표가 없는 행에 approx 가 있으면 다리마다 개략 선형을 그린다 (경유 좌표를 이은 직선)
    bridges = [[[37.0, 131.0], [37.0, 131.02]], [[37.0, 131.02], [37.0001, 131.04]]]
    row = _approx_row(0, "가상선", "가람역", "다솔역", bridges)
    result = build(_inputs([row]), _config())
    section = _sections(result.doc)[0]
    assert section["geometry_kind"] == "approx"
    assert section["plan_status"] == "draft"
    assert "osm_name" not in section
    assert "approx" not in section
    feature = result.sections["features"][0]
    assert feature["properties"] == {
        "line_id": "line-a",
        "section_id": "line-a-1",
        "geometry_kind": "approx",
    }
    assert feature["geometry"]["type"] == "MultiLineString"
    assert feature["geometry"]["coordinates"] == [
        [[131.0, 37.0], [131.02, 37.0]],
        [[131.02, 37.0], [131.04, 37.0001]],
    ]


def _approx_inputs(row: dict[str, Any], operating: list[Station]) -> BuildInputs:
    return BuildInputs(
        rows=[row],
        osm=_osm(),
        stations=STATIONS,
        operating=operating,
        videos={},
        as_of="2026-11-28",
    )


def test_build_lines_approx_nearby_only_near_vertices() -> None:
    # 개략 선은 경유지(꼭짓점)만 본다 — 두 꼭짓점 사이 직선 위의 역은 빠진다
    row = _approx_row(0, "가상선", "가람역", "다솔역", [[[37.0, 131.0], [37.0, 131.04]]])
    operating = [
        Station("꼭짓점역", 37.0003, 131.0, ("기존1호선",)),
        Station("중간역", 37.0, 131.02, ("기존2호선",)),
    ]
    section = _sections(build(_approx_inputs(row, operating), _config()).doc)[0]
    assert [n["station"] for n in section["nearby_stations"]] == ["꼭짓점"]


def test_build_lines_approx_nearby_follows_vertex_order_once() -> None:
    # 둘째 꼭짓점 옆의 역도 든다. 한 역이 두 꼭짓점 근처면 한 번만 든다
    row = _approx_row(
        0, "가상선", "가람역", "다솔역", [[[37.0, 131.0], [37.0, 131.04], [37.0003, 131.04]]]
    )
    operating = [
        Station("둘째역", 37.0002, 131.04, ("기존3호선",)),
        Station("첫째역", 37.0002, 131.0, ("기존1호선",)),
        Station("둘째역", 37.0002, 131.04, ("기존3호선",)),
    ]
    section = _sections(build(_approx_inputs(row, operating), _config()).doc)[0]
    assert [n["station"] for n in section["nearby_stations"]] == ["첫째", "둘째"]


def test_build_lines_osm_link_wins_over_approx() -> None:
    row = _approx_row(0, "가상선", "가람역", "다솔역", [[[36.0, 130.0], [36.0, 130.1]]])
    result = build(_inputs([row]), _config({0: NAME_LINK}))
    section = _sections(result.doc)[0]
    assert section["geometry_kind"] == "osm"
    assert section["osm_name"] == "가상선"


def test_build_lines_approx_needs_two_distinct_points() -> None:
    row = _approx_row(0, "가상선", "가람역", "다솔역", [[[37.0, 131.0], [37.0, 131.0]]])
    with pytest.raises(ValueError):
        build(_inputs([row]), _config())


def test_build_lines_plan_status_copied_only_when_present() -> None:
    plain = _row(0, "가상선", "가람지구", "다솔지구")
    draft = _approx_row(1, "가상선", "가람역", "다솔역", [[[37.0, 131.0], [37.0, 131.04]]])
    doc = build(_inputs([plain, draft]), _config()).doc
    first, second = _sections(doc)
    assert "plan_status" not in first
    assert second["plan_status"] == "draft"


def test_build_lines_approx_section_does_not_drop_plan_status() -> None:
    row = _approx_row(0, "가상선", "가람역", "다솔역", [[[37.0, 131.0], [37.0, 131.04]]])
    doc = build(_inputs([row]), _config()).doc
    assert lines_schema.validate(doc) == []


def test_build_lines_undecided_stop_marks_nearby_station() -> None:
    # 수립안 노선도에 이름만 있고 역 위치가 정해지지 않은 경유지(청라 같은 곳) — 개략 선이 지나는
    # 운영 역 항목에 「위치 미정」 표식과 노선도 이름을 붙인다. 위치에 대한 새 사실은 넣지 않는다.
    row = _approx_row(0, "가상선", "가람역", "다솔역", [[[37.0, 131.0], [37.0, 131.04]]])
    row["undecided_stops"] = [{"near_station": "꼭짓점", "plan_name": "꼭지"}]
    operating = [Station("꼭짓점역", 37.0003, 131.0, ("기존1호선",))]
    section = _sections(build(_approx_inputs(row, operating), _config()).doc)[0]
    assert section["nearby_stations"] == [
        {"station": "꼭짓점", "lines": ["기존1호선"], "position": "undecided", "plan_name": "꼭지"}
    ]
    assert "undecided_stops" not in section


def test_build_lines_undecided_stop_without_matching_station_raises() -> None:
    row = _approx_row(0, "가상선", "가람역", "다솔역", [[[37.0, 131.0], [37.0, 131.04]]])
    row["undecided_stops"] = [{"near_station": "없는역", "plan_name": "없음"}]
    operating = [Station("꼭짓점역", 37.0003, 131.0, ("기존1호선",))]
    with pytest.raises(ValueError):
        build(_approx_inputs(row, operating), _config())
