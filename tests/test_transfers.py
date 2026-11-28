"""transfers 모듈 테스트 — 신규 역 ↔ 기존 역 대조 (CONTRACT §4).

거리 기대값은 CONTRACT §3 의 dist_m 공식과 conftest.py 의 참고 거리다.
"""

from __future__ import annotations

import unicodedata
from pathlib import Path

import pytest

from pipeline.schema import LatLon, Station, Transfer
from pipeline.transfers import (
    load_existing_stations,
    match_transfers,
    normalize_station_name,
    stations_near_line,
)

REAL_CSV = Path(__file__).parents[2] / "basic_data2" / "station_coords_canonical.csv"

# 위도 37 에서 경도 0.0001도 ≈ 8.88 m, 위도 0.0001도 ≈ 11.12 m


# ── normalize_station_name ──────────────────────────────────────────────


def test_transfers_normalize_strips_trailing_station_suffix() -> None:
    assert normalize_station_name("서울역") == "서울"
    assert normalize_station_name("서울역") == normalize_station_name("서울")


def test_transfers_normalize_removes_parenthetical_note() -> None:
    assert normalize_station_name("흑석(중앙대입구)") == "흑석"
    assert normalize_station_name("다솔역(가상대입구)") == "다솔"


def test_transfers_normalize_removes_fullwidth_parentheses() -> None:
    assert normalize_station_name("흑석（중앙대입구）") == "흑석"


def test_transfers_normalize_removes_all_whitespace() -> None:
    assert normalize_station_name(" 나루 역 ") == "나루"
    assert normalize_station_name("가산\t디지털　단지") == "가산디지털단지"


def test_transfers_normalize_lowercases_latin() -> None:
    assert normalize_station_name("DMC역") == "dmc"


def test_transfers_normalize_applies_nfc() -> None:
    # macOS 파일명처럼 자모가 풀린(NFD) 이름도 같은 값이 된다
    nfd = unicodedata.normalize("NFD", "서울역")
    assert nfd != "서울역"
    assert normalize_station_name(nfd) == "서울"


def test_transfers_normalize_keeps_lone_suffix() -> None:
    # 지우면 빈 문자열이 되는 경우는 그대로 둔다
    assert normalize_station_name("역") == "역"


def test_transfers_normalize_keeps_inner_station_char() -> None:
    assert normalize_station_name("역삼") == "역삼"
    assert normalize_station_name("역곡역") == "역곡"


def test_transfers_normalize_removes_multiple_and_nested_parentheses() -> None:
    assert normalize_station_name("가(나)다(라)") == "가다"
    assert normalize_station_name("가(나(다))라") == "가라"


@pytest.mark.parametrize(
    "name",
    [
        "서울역",
        "흑석(중앙대입구)",
        " 나루 역 ",
        "다솔역(가상대입구)",
        "역",
        "DMC역",
        "4.19민주묘지",
    ],
)
def test_transfers_normalize_is_idempotent(name: str) -> None:
    once = normalize_station_name(name)
    assert normalize_station_name(once) == once


# ── match_transfers ─────────────────────────────────────────────────────


def test_transfers_match_fixture_reference(
    new_stations: list[Station], existing_stations: list[Station]
) -> None:
    # CONTRACT §4.1 픽스처 기준
    result = match_transfers(new_stations, existing_stations, 100.0)
    assert len(result) == 2
    dasol, maru = result
    assert dasol.new_station == "다솔"
    assert dasol.existing_station == "다솔"
    assert dasol.lines == ("기존1호선", "기존2호선")
    assert dasol.distance_m == pytest.approx(34.52, abs=0.01)
    assert dasol.matched_by == "name"
    assert dasol.at == (37.0003, 131.0201)
    assert maru.new_station == "마루"
    assert maru.existing_station == "새터"
    assert maru.lines == ("기존2호선",)
    assert maru.distance_m == pytest.approx(23.95, abs=0.01)
    assert maru.matched_by == "distance"
    assert maru.at == (37.0002, 131.0299)


def test_transfers_match_same_name_far_away_is_not_transfer(
    new_stations: list[Station], existing_stations: list[Station]
) -> None:
    # 신규 나루역 ↔ 기존 나루 는 17.8 km 밖 — 이름만 같은 다른 역
    result = match_transfers(new_stations, existing_stations, 100.0)
    assert [t for t in result if t.new_station == "나루역"] == []
    # 임계를 아무리 넉넉히 줘도 거리 안에 들어와야만 잡힌다
    far = match_transfers(new_stations[1:2], existing_stations[3:4], 17_000.0)
    assert far == []
    near = match_transfers(new_stations[1:2], existing_stations[3:4], 18_000.0)
    assert [(t.existing_station, t.matched_by) for t in near] == [("나루", "name")]
    assert near[0].distance_m == pytest.approx(17759.93, abs=0.01)


def test_transfers_match_name_normalization_seoul() -> None:
    # "서울" ↔ "서울역", 괄호 부기, 공백
    new = [Station("서울", 37.0, 131.0, ("신규선",))]
    existing = [
        Station("서울역", 37.0001, 131.0, ("1호선",)),
        Station("서울 역(가상)", 37.0002, 131.0, ("4호선",)),
    ]
    result = match_transfers(new, existing, 100.0)
    assert len(result) == 1
    assert result[0].existing_station == "서울"
    assert result[0].new_station == "서울"
    assert result[0].lines == ("1호선", "4호선")
    assert result[0].matched_by == "name"
    assert result[0].at == (37.0001, 131.0)


def test_transfers_match_keeps_original_new_station_name() -> None:
    new = [Station("흑석(중앙대입구)", 37.0, 131.0, ("신규선",))]
    existing = [Station("흑석", 37.0, 131.0001, ("9호선",))]
    result = match_transfers(new, existing, 50.0)
    assert result == [
        Transfer(
            new_station="흑석(중앙대입구)",
            existing_station="흑석",
            lines=("9호선",),
            distance_m=result[0].distance_m,
            matched_by="name",
            at=(37.0, 131.0001),
        )
    ]
    assert result[0].distance_m == pytest.approx(8.88, abs=0.01)


def test_transfers_match_different_name_close_is_candidate_only() -> None:
    # 이름은 다르지만 아주 가까운 역 — "distance" 후보로만 표시
    new = [Station("총신", 37.0, 131.0, ("신규선",))]
    existing = [Station("이수", 37.0, 131.0001, ("7호선",))]
    result = match_transfers(new, existing, 100.0)
    assert [(t.existing_station, t.matched_by, t.lines) for t in result] == [
        ("이수", "distance", ("7호선",))
    ]


def test_transfers_match_one_new_station_many_existing_lines() -> None:
    # 한 신규 역이 여러 기존 노선과 만난다 — 줄 하나에 노선 여럿 + 같은 이름의 다른 줄
    new = [Station("가온", 37.0, 131.0, ("신규선",))]
    existing = [
        Station("가온", 37.0002, 131.0, ("3호선", "1호선")),
        Station("가온역", 37.0001, 131.0, ("2호선", "1호선")),
        Station("가온", 37.0003, 131.0, ("공항선",)),
    ]
    result = match_transfers(new, existing, 100.0)
    assert len(result) == 1
    # 합집합, 오름차순, 중복 없음
    assert result[0].lines == ("1호선", "2호선", "3호선", "공항선")
    # 가장 가까운 줄의 거리와 좌표
    assert result[0].at == (37.0001, 131.0)
    assert result[0].distance_m == pytest.approx(11.12, abs=0.01)


def test_transfers_match_name_and_distance_groups_together() -> None:
    # 같은 신규 역에 이름 대조와 거리 후보가 함께 나온다 — name 이 먼저
    new = [Station("가온", 37.0, 131.0, ("신규선",))]
    existing = [
        Station("다른역", 37.0, 131.0001, ("2호선",)),  # 더 가깝지만 이름이 다르다
        Station("가온", 37.0005, 131.0, ("1호선",)),
    ]
    result = match_transfers(new, existing, 100.0)
    assert [(t.existing_station, t.matched_by) for t in result] == [
        ("가온", "name"),
        ("다른", "distance"),
    ]


def test_transfers_match_excludes_own_line() -> None:
    # 연장 구간의 끝이 자기 노선의 기존 역과 만나는 경우는 환승이 아니다
    new = [Station("끝말", 37.0, 131.0, ("9호선",))]
    existing = [Station("끝말", 37.0, 131.0, ("9호선",))]
    assert match_transfers(new, existing, 100.0) == []


def test_transfers_match_own_line_removed_but_other_lines_remain() -> None:
    new = [Station("끝말", 37.0, 131.0, ("9호선",))]
    existing = [Station("끝말", 37.0, 131.0, ("9호선", "5호선"))]
    result = match_transfers(new, existing, 100.0)
    assert [t.lines for t in result] == [("5호선",)]
    assert result[0].distance_m == 0.0


def test_transfers_match_boundary_distance_is_inclusive() -> None:
    new = [Station("가온", 37.0, 131.0, ("신규선",))]
    existing = [Station("가온", 37.001, 131.0, ("1호선",))]
    d = match_transfers(new, existing, 1_000.0)[0].distance_m
    assert d == pytest.approx(111.195, abs=0.001)
    assert len(match_transfers(new, existing, d)) == 1
    assert match_transfers(new, existing, d - 0.001) == []


def test_transfers_match_tie_distance_uses_earlier_row() -> None:
    # 적도·본초자오선에서 동서로 대칭이면 거리가 비트까지 같다 — 입력에서 앞선 줄의 좌표를 쓴다
    new = [Station("가온", 0.0, 0.0, ("신규선",))]
    east = Station("가온", 0.0, 0.5, ("1호선",))
    west = Station("가온", 0.0, -0.5, ("2호선",))
    first = match_transfers(new, [east, west], 100_000.0)
    second = match_transfers(new, [west, east], 100_000.0)
    assert first[0].distance_m == second[0].distance_m
    assert first[0].at == (0.0, 0.5)
    assert second[0].at == (0.0, -0.5)
    assert first[0].lines == second[0].lines == ("1호선", "2호선")


def test_transfers_match_result_order() -> None:
    # 신규 역 입력 순서 → name 먼저 → 거리 오름차순 → 기존 역 이름 오름차순
    new = [
        Station("나", 37.0, 131.01, ("신규선",)),
        Station("가", 37.0, 131.0, ("신규선",)),
    ]
    existing = [
        Station("하", 37.0, 131.0002, ("3호선",)),
        Station("파", 37.0, 131.0001, ("2호선",)),
        Station("타", 37.0, 131.0001, ("4호선",)),
        Station("가", 37.0, 131.0005, ("1호선",)),
        Station("나", 37.0, 131.0101, ("1호선",)),
    ]
    result = match_transfers(new, existing, 100.0)
    assert [(t.new_station, t.existing_station) for t in result] == [
        ("나", "나"),
        ("가", "가"),
        ("가", "타"),
        ("가", "파"),
        ("가", "하"),
    ]


def test_transfers_match_is_deterministic_regardless_of_existing_order() -> None:
    new = [Station("가", 37.0, 131.0, ("신규선",))]
    existing = [
        Station("하", 37.0, 131.0002, ("3호선",)),
        Station("파", 37.0, 131.0001, ("2호선",)),
        Station("가", 37.0, 131.0005, ("1호선", "6호선")),
    ]
    assert match_transfers(new, existing, 100.0) == match_transfers(
        new, list(reversed(existing)), 100.0
    )


def test_transfers_match_empty_inputs() -> None:
    assert match_transfers([], [Station("가", 37.0, 131.0, ("1호선",))], 100.0) == []
    assert match_transfers([Station("가", 37.0, 131.0, ("신규선",))], [], 100.0) == []


def test_transfers_match_existing_without_lines_is_not_transfer() -> None:
    # 기존 노선을 모르면 연결 노선이 비어 환승으로 싣지 않는다
    new = [Station("가", 37.0, 131.0, ("신규선",))]
    assert match_transfers(new, [Station("가", 37.0, 131.0)], 100.0) == []


def test_transfers_match_does_not_mutate_inputs(
    new_stations: list[Station], existing_stations: list[Station]
) -> None:
    new_before, existing_before = list(new_stations), list(existing_stations)
    match_transfers(new_stations, existing_stations, 100.0)
    assert new_stations == new_before
    assert existing_stations == existing_before


@pytest.mark.parametrize("max_m", [-1.0, float("nan"), float("inf")])
def test_transfers_match_invalid_max_m_raises(max_m: float) -> None:
    with pytest.raises(ValueError, match="max_m"):
        match_transfers([], [], max_m)


def test_transfers_match_blank_station_name_raises() -> None:
    # 정규화하면 빈 이름 — 서로 다른 역이 한 묶음이 되지 않도록 막는다
    good = [Station("가", 37.0, 131.0, ("신규선",))]
    with pytest.raises(ValueError, match="이름"):
        match_transfers(good, [Station("(부기만)", 37.0, 131.0, ("1호선",))], 100.0)
    with pytest.raises(ValueError, match="이름"):
        match_transfers([Station("  ", 37.0, 131.0)], good, 100.0)


# ── stations_near_line ──────────────────────────────────────────────────

LINE_WE: list[LatLon] = [(37.0, 131.0), (37.0, 131.01), (37.0, 131.02)]


def test_transfers_near_line_filters_by_distance() -> None:
    near = Station("가까움", 37.0005, 131.005)  # 선에서 약 55.6 m
    far = Station("멂", 37.002, 131.005)  # 약 222 m
    assert stations_near_line([LINE_WE], [far, near], 100.0) == [near]


def test_transfers_near_line_uses_segment_not_vertices() -> None:
    # 꼭짓점에서는 444 m 떨어졌지만 선분에서는 11 m
    mid = Station("가운데", 37.0001, 131.005)
    assert stations_near_line([LINE_WE], [mid], 20.0) == [mid]


def test_transfers_near_line_beyond_end_uses_endpoint_distance() -> None:
    # 선의 끝 너머 — 수선의 발이 선분 밖이면 끝점까지 거리 (약 88.8 m)
    beyond = Station("끝너머", 37.0, 131.021)
    assert stations_near_line([LINE_WE], [beyond], 80.0) == []
    assert stations_near_line([LINE_WE], [beyond], 90.0) == [beyond]


def test_transfers_near_line_orders_along_path() -> None:
    a = Station("동쪽", 37.0001, 131.018)
    b = Station("서쪽", 37.0001, 131.002)
    c = Station("가운데", 37.0001, 131.012)
    assert stations_near_line([LINE_WE], [a, b, c], 50.0) == [b, c, a]


def test_transfers_near_line_orders_by_line_index_first() -> None:
    # 선 목록의 순서가 경로 순서다 — 좌표가 아니라 선 번호가 먼저
    line0: list[LatLon] = [(37.0, 131.05), (37.0, 131.06)]
    line1: list[LatLon] = [(37.0, 131.0), (37.0, 131.01)]
    on0 = Station("둘째줄", 37.0, 131.055)
    on1 = Station("첫줄", 37.0, 131.005)
    assert stations_near_line([line0, line1], [on1, on0], 10.0) == [on0, on1]


def test_transfers_near_line_same_position_keeps_input_order_and_duplicates() -> None:
    # 묶지 않고 중복도 그대로, 입력 객체를 그대로 돌려준다
    s1 = Station("다솔", 37.0, 131.005, ("기존1호선",))
    s2 = Station("다솔", 37.0, 131.005, ("기존2호선",))
    result = stations_near_line([LINE_WE], [s2, s1, s2], 10.0)
    assert [id(s) for s in result] == [id(s2), id(s1), id(s2)]


def test_transfers_near_line_ignores_short_lines_and_empty_geometry() -> None:
    s = Station("가", 37.0, 131.0)
    assert stations_near_line([], [s], 100.0) == []
    assert stations_near_line([[(37.0, 131.0)], []], [s], 100.0) == []
    assert stations_near_line([[(37.0, 131.0)], LINE_WE], [s], 100.0) == [s]


def test_transfers_near_line_degenerate_segment() -> None:
    # 같은 점 두 개짜리 선분은 그 점까지 거리
    s = Station("가", 37.0001, 131.0)
    assert stations_near_line([[(37.0, 131.0), (37.0, 131.0)]], [s], 20.0) == [s]
    assert stations_near_line([[(37.0, 131.0), (37.0, 131.0)]], [s], 5.0) == []


def test_transfers_near_line_fixture(new_stations: list[Station]) -> None:
    line: list[LatLon] = [(37.0, 131.0), (37.0, 131.03)]
    assert stations_near_line([line], list(reversed(new_stations)), 1.0) == new_stations


def test_transfers_near_line_invalid_max_m_raises() -> None:
    with pytest.raises(ValueError, match="max_m"):
        stations_near_line([LINE_WE], [], -0.1)


# ── load_existing_stations ──────────────────────────────────────────────

CSV_HEADER = "station,line,lines,first,last,key,line_key,lat,lng,coord_src\n"


def _write_csv(path: Path, body: str, *, bom: bool = True) -> Path:
    path.write_text(CSV_HEADER + body, encoding="utf-8-sig" if bom else "utf-8")
    return path


def test_transfers_load_reads_rows_in_file_order(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path / "stations.csv",
        "다솔,기존1호선,기존1호선·기존2호선,20150101,20260630,다솔,기존1호선,37.0003,131.0201,line\n"
        "새터,기존2호선,기존2호선,20150101,20260630,새터,기존2호선,37.0002,131.0299,alias\n",
    )
    assert load_existing_stations(csv_path) == [
        Station("다솔", 37.0003, 131.0201, ("기존1호선", "기존2호선")),
        Station("새터", 37.0002, 131.0299, ("기존2호선",)),
    ]


def test_transfers_load_handles_file_without_bom(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path / "s.csv", "가,1호선,1호선,1,2,가,1호선,37.0,131.0,line\n", bom=False
    )
    assert load_existing_stations(csv_path) == [Station("가", 37.0, 131.0, ("1호선",))]


def test_transfers_load_falls_back_to_line_column(tmp_path: Path) -> None:
    # lines 열이 비어 있으면 line 열을 쓴다
    csv_path = _write_csv(tmp_path / "s.csv", "가,1호선,,1,2,가,1호선,37.0,131.0,line\n")
    assert load_existing_stations(csv_path)[0].lines == ("1호선",)


def test_transfers_load_keeps_spaces_inside_line_names(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path / "s.csv",
        "검암,경의선,경의선 · 공항철도 1호선,1,2,검암,경의선,37.0,131.0,line\n",
    )
    assert load_existing_stations(csv_path)[0].lines == ("경의선", "공항철도 1호선")


def test_transfers_load_missing_column_raises(tmp_path: Path) -> None:
    path = tmp_path / "s.csv"
    path.write_text("station,lines,lat\n가,1호선,37.0\n", encoding="utf-8")
    with pytest.raises(ValueError, match="lng"):
        load_existing_stations(path)


def test_transfers_load_bad_coordinate_raises_with_row_number(tmp_path: Path) -> None:
    csv_path = _write_csv(
        tmp_path / "s.csv",
        "가,1호선,1호선,1,2,가,1호선,37.0,131.0,line\n나,1호선,1호선,1,2,나,1호선,,131.0,line\n",
    )
    with pytest.raises(ValueError, match="3행"):
        load_existing_stations(csv_path)


def test_transfers_load_blank_station_raises(tmp_path: Path) -> None:
    csv_path = _write_csv(tmp_path / "s.csv", " ,1호선,1호선,1,2,가,1호선,37.0,131.0,line\n")
    with pytest.raises(ValueError, match="station"):
        load_existing_stations(csv_path)


def test_transfers_load_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_existing_stations(tmp_path / "none.csv")


def test_transfers_load_then_match(tmp_path: Path) -> None:
    # 로더 결과가 match_transfers 에 그대로 들어간다
    csv_path = _write_csv(
        tmp_path / "s.csv",
        "다솔역,기존1호선,기존1호선·기존2호선,1,2,다솔역,기존1호선,37.0003,131.0201,line\n",
    )
    result = match_transfers(
        [Station("다솔", 37.0, 131.02, ("가상선",))], load_existing_stations(csv_path), 100.0
    )
    assert [(t.existing_station, t.lines, t.matched_by) for t in result] == [
        ("다솔", ("기존1호선", "기존2호선"), "name")
    ]


@pytest.mark.skipif(not REAL_CSV.exists(), reason="기존 역 원본 CSV 가 이 환경에 없다")
def test_transfers_load_real_csv() -> None:
    # 원본은 저장소 밖 읽기 전용 자료 — 있을 때만 모양을 확인한다
    stations = load_existing_stations(REAL_CSV)
    assert len(stations) == 537
    assert all(s.lines for s in stations)
    seoul = [s for s in stations if s.name == "서울역"]
    assert len(seoul) == 1
    assert "1호선" in seoul[0].lines and "4호선" in seoul[0].lines
    # 실제 동명 역: 양평(5호선)과 양평(중앙선)은 서로 먼 곳이다
    yp5 = next(s for s in stations if s.name == "양평" and s.lines == ("5호선",))
    result = match_transfers([Station("양평", yp5.lat, yp5.lon, ("신규선",))], stations, 300.0)
    assert [(t.existing_station, t.lines, t.matched_by) for t in result] == [
        ("양평", ("5호선",), "name")
    ]
    # 신규 "서울" 을 서울역 자리에 두면 이름 대조로 잡힌다
    hit = match_transfers(
        [Station("서울", seoul[0].lat, seoul[0].lon, ("신규선",))], stations, 300.0
    )
    assert hit[0].existing_station == "서울"
    assert hit[0].matched_by == "name"
    assert hit[0].distance_m == 0.0
