"""geometry 모듈 테스트 — docs/CONTRACT.md §3 의 규칙을 고정한다.

좌표는 픽스처와 같은 가상 위치(위도 37, 경도 131)다.
참고 거리: 위도 37 에서 경도 0.01도 = 888.04 m, 위도 0.01도 = 1111.95 m.
"""

from __future__ import annotations

import math

import pytest

from pipeline.geometry import (
    dist_m,
    join_ways,
    length_m,
    one_direction,
    point_segment_dist_m,
    simplify,
    split_at,
)
from pipeline.schema import DEFAULT_JOIN_TOL_M, EARTH_RADIUS_M, LatLon, Way

# 위도 37 에서 경도 0.01도, 위도 0.01도의 길이(m)
LON_001_M = 888.04
LAT_001_M = 1111.95

A: LatLon = (37.0, 131.0)
B: LatLon = (37.0, 131.01)
C: LatLon = (37.0, 131.02)
D: LatLon = (37.0, 131.03)


def _way(way_id: int, points: list[LatLon]) -> Way:
    return Way(id=way_id, tags={}, points=points)


# ---------------------------------------------------------------- dist_m


def test_geometry_dist_same_point_is_zero() -> None:
    assert dist_m(A, A) == 0.0


def test_geometry_dist_reference_distances() -> None:
    assert dist_m(A, B) == pytest.approx(LON_001_M, abs=0.01)
    assert dist_m((37.0, 131.0), (37.01, 131.0)) == pytest.approx(LAT_001_M, abs=0.01)


def test_geometry_dist_follows_contract_formula() -> None:
    p: LatLon = (37.0, 131.0)
    q: LatLon = (37.02, 131.03)
    x = math.radians(0.03) * math.cos(math.radians(37.01))
    y = math.radians(0.02)
    assert dist_m(p, q) == pytest.approx(EARTH_RADIUS_M * math.hypot(x, y), rel=1e-12)


def test_geometry_dist_is_symmetric() -> None:
    p: LatLon = (37.0, 131.0)
    q: LatLon = (37.123, 131.456)
    assert dist_m(p, q) == dist_m(q, p)


# -------------------------------------------------- point_segment_dist_m


def test_geometry_point_segment_perpendicular_foot_inside() -> None:
    # 선분 가운데에서 북쪽으로 0.001도(약 111.2 m) 떨어진 점
    p: LatLon = (37.001, 131.005)
    assert point_segment_dist_m(p, A, B) == pytest.approx(LAT_001_M / 10, abs=0.01)


def test_geometry_point_segment_foot_outside_uses_nearest_end() -> None:
    # 선분의 동쪽 끝보다 더 동쪽 — 수선의 발이 선분 밖이다
    p: LatLon = (37.0, 131.02)
    assert point_segment_dist_m(p, A, B) == pytest.approx(LON_001_M, abs=0.01)
    assert point_segment_dist_m(p, B, A) == pytest.approx(LON_001_M, abs=0.01)


def test_geometry_point_segment_degenerate_segment() -> None:
    p: LatLon = (37.01, 131.0)
    assert point_segment_dist_m(p, A, A) == pytest.approx(LAT_001_M, abs=0.01)


def test_geometry_point_segment_point_on_segment_is_zero() -> None:
    assert point_segment_dist_m((37.0, 131.005), A, B) == pytest.approx(0.0, abs=1e-6)
    assert point_segment_dist_m(A, A, B) == 0.0


# -------------------------------------------------------------- simplify


def test_geometry_simplify_zero_points() -> None:
    assert simplify([], 10.0) == []


def test_geometry_simplify_one_point() -> None:
    assert simplify([A], 10.0) == [A]


def test_geometry_simplify_two_points_returns_copy() -> None:
    src = [A, B]
    out = simplify(src, 10.0)
    assert out == src
    assert out is not src


def test_geometry_simplify_non_positive_tol_returns_copy() -> None:
    src = [A, (37.0005, 131.005), B]
    for tol in (0.0, -1.0):
        out = simplify(src, tol)
        assert out == src
        assert out is not src


def test_geometry_simplify_drops_point_within_tol() -> None:
    # 가운데 점이 직선에서 약 1.1 m 벗어남
    mid: LatLon = (37.00001, 131.005)
    assert simplify([A, mid, B], 5.0) == [A, B]


def test_geometry_simplify_keeps_point_beyond_tol() -> None:
    # 가운데 점이 직선에서 약 111 m 벗어남
    mid: LatLon = (37.001, 131.005)
    assert simplify([A, mid, B], 5.0) == [A, mid, B]


def test_geometry_simplify_keeps_order_and_ends() -> None:
    bump1: LatLon = (37.001, 131.005)
    near: LatLon = (37.00001, 131.015)
    bump2: LatLon = (37.001, 131.025)
    out = simplify([A, bump1, B, near, C, bump2, D], 5.0)
    assert out == [A, bump1, B, C, bump2, D]


def test_geometry_simplify_duplicate_points() -> None:
    # 모든 점이 같아도 첫 점과 끝 점은 남는다
    assert simplify([A, A, A, A], 5.0) == [A, A]
    # 중복 점이 섞여 있어도 굽은 점은 남는다
    mid: LatLon = (37.001, 131.005)
    assert simplify([A, A, mid, mid, B, B], 5.0) == [A, mid, B]


def test_geometry_simplify_closed_ring() -> None:
    # 첫 점과 끝 점이 같은 고리 — 선분이 점으로 줄어도 먼 점은 남는다
    far: LatLon = (37.01, 131.01)
    assert simplify([A, B, far, A], 5.0) == [A, B, far, A]


def test_geometry_simplify_long_line_no_recursion_limit() -> None:
    # 지그재그 3천 점 — 모든 점이 남아야 하고 재귀 한도에 걸리지 않아야 한다
    pts: list[LatLon] = [
        (37.0 + (0.001 if i % 2 else 0.0), 131.0 + i * 0.0001) for i in range(3000)
    ]
    assert simplify(pts, 1.0) == pts


def test_geometry_simplify_does_not_mutate_input() -> None:
    src = [A, (37.00001, 131.005), B]
    snapshot = list(src)
    simplify(src, 5.0)
    assert src == snapshot


# ------------------------------------------------------------- join_ways


def test_geometry_join_empty_input() -> None:
    assert join_ways([]) == []


def test_geometry_join_drops_ways_with_fewer_than_two_points() -> None:
    ways = [_way(1, []), _way(2, [A]), _way(3, [A, B])]
    assert join_ways(ways) == [[A, B]]
    assert join_ways([_way(1, []), _way(2, [A])]) == []


def test_geometry_join_single_way_returns_copy() -> None:
    way = _way(1, [A, B])
    out = join_ways([way])
    assert out == [[A, B]]
    assert out[0] is not way.points


def test_geometry_join_shared_point_kept_once() -> None:
    out = join_ways([_way(1, [A, B]), _way(2, [B, C])])
    assert out == [[A, B, C]]


def test_geometry_join_reversed_way_at_tail() -> None:
    # 2번 way 가 반대 방향으로 적혀 있다
    out = join_ways([_way(1, [A, B]), _way(2, [C, B])])
    assert out == [[A, B, C]]


def test_geometry_join_extends_front() -> None:
    # 씨앗(1번)의 앞쪽에 붙는 way — 그대로 붙는 것과 뒤집어 붙는 것
    assert join_ways([_way(1, [B, C]), _way(2, [A, B])]) == [[A, B, C]]
    assert join_ways([_way(1, [B, C]), _way(2, [B, A])]) == [[A, B, C]]


def test_geometry_join_seed_direction_is_kept() -> None:
    # 씨앗은 뒤집지 않는다 — 1번이 동→서이면 결과도 동→서
    out = join_ways([_way(1, [C, B]), _way(2, [A, B]), _way(3, [C, D])])
    assert out == [[D, C, B, A]]


def test_geometry_join_near_points_within_tol_both_kept() -> None:
    near_b: LatLon = (37.0, 131.010005)  # B 에서 약 0.44 m
    out = join_ways([_way(1, [A, B]), _way(2, [near_b, C])])
    assert out == [[A, B, near_b, C]]


def test_geometry_join_gap_beyond_tol_stays_separate() -> None:
    far_b: LatLon = (37.0, 131.01002)  # B 에서 약 1.78 m
    out = join_ways([_way(1, [A, B]), _way(2, [far_b, C])])
    assert out == [[A, B], [far_b, C]]
    # 허용 오차를 넓히면 이어진다
    assert join_ways([_way(1, [A, B]), _way(2, [far_b, C])], tol_m=2.0) == [[A, B, far_b, C]]


def test_geometry_join_input_order_does_not_matter() -> None:
    ways = [_way(3, [C, D]), _way(1, [A, B]), _way(2, [C, B])]
    assert join_ways(ways) == [[A, B, C, D]]
    assert join_ways(list(reversed(ways))) == [[A, B, C, D]]


def test_geometry_join_duplicate_points_inside_way_are_kept() -> None:
    # way 안의 중복 점은 건드리지 않는다 — 겹침을 줄이는 것은 이음 점뿐이다
    out = join_ways([_way(1, [A, A, B]), _way(2, [B, B, C])])
    assert out == [[A, A, B, B, C]]


def test_geometry_join_duplicate_way_makes_round_trip() -> None:
    # 같은 선형이 두 번 들어오면 한쪽 끝에서 되돌아 붙는다(왕복) — 버리지 않는다
    out = join_ways([_way(1, [A, B]), _way(2, [A, B])])
    assert out == [[A, B, A]]


def test_geometry_join_branch_picks_smaller_id() -> None:
    # B 에서 동쪽(2번)과 북쪽(3번)으로 갈라진다 — 거리가 같으므로 id 가 작은 2번이 이어진다
    north: LatLon = (37.01, 131.01)
    out = join_ways([_way(1, [A, B]), _way(3, [B, north]), _way(2, [B, C])])
    assert out == [[A, B, C], [B, north]]


def test_geometry_join_branch_picks_nearest_before_id() -> None:
    # 3번은 정확히 맞닿고 2번은 0.44 m 떨어져 있다 — 가까운 3번이 먼저
    near_b: LatLon = (37.0, 131.010005)
    north: LatLon = (37.01, 131.01)
    out = join_ways([_way(1, [A, B]), _way(2, [near_b, C]), _way(3, [B, north])])
    assert out == [[A, B, north], [near_b, C]]


def test_geometry_join_parallel_tracks_stay_two_lines() -> None:
    # 복선: 약 4.4 m 떨어져 나란한 두 way. 끝점이 허용 오차 밖이라 이어지지 않는다
    up = [A, B]
    down: list[LatLon] = [(37.00004, 131.0), (37.00004, 131.01)]
    lines = join_ways([_way(1, up), _way(2, down)])
    assert lines == [up, down]
    # 전부 더하면 두 배가 된다 — 노선 길이는 한 선만 넘겨서 잰다
    assert length_m(lines) == pytest.approx(2 * LON_001_M, abs=0.02)
    assert length_m(lines[:1]) == pytest.approx(LON_001_M, abs=0.01)


def test_geometry_join_parallel_tracks_meeting_at_both_ends_make_round_trip() -> None:
    # 복선의 두 선이 양 끝에서 만나면 한 선으로 이어져 왕복 선이 된다(알려진 한계).
    # 한쪽 선만 고르는 일은 호출하는 쪽이 한다
    mid_up: LatLon = (37.00002, 131.005)
    mid_down: LatLon = (36.99998, 131.005)
    lines = join_ways([_way(1, [A, mid_up, B]), _way(2, [A, mid_down, B])])
    assert lines == [[A, mid_up, B, mid_down, A]]


def test_geometry_join_closed_loop_does_not_duplicate() -> None:
    north: LatLon = (37.01, 131.005)
    out = join_ways([_way(1, [A, B]), _way(2, [B, north]), _way(3, [north, A])])
    assert out == [[A, B, north, A]]


def test_geometry_join_fixture_new_line(new_line_ways: list[Way]) -> None:
    # CONTRACT §3.1 픽스처 기준: 101 + 102(뒤집음) + 103, 그리고 104
    out = join_ways(new_line_ways)
    assert out == [
        [
            (37.0, 131.0),
            (37.0, 131.005),
            (37.0, 131.01),
            (37.0, 131.02),
            (37.0, 131.020005),
            (37.001, 131.025),
            (37.0, 131.03),
        ],
        [(37.0, 131.04), (37.0, 131.05)],
    ]


def test_geometry_join_fixture_branch_line(ways: list[Way]) -> None:
    # 101 끝에서 102(가상선)와 105(가상지선)가 갈라진다 — 105 는 따로 선이 된다
    picked = [w for w in ways if w.id in (101, 102, 105)]
    out = join_ways(picked)
    assert len(out) == 2
    assert out[0][0] == (37.0, 131.0)
    assert out[0][-1] == (37.0, 131.02)
    assert out[1] == [(37.0, 131.01), (37.005, 131.01), (37.01, 131.01)]


def test_geometry_join_default_tol_is_contract_constant(new_line_ways: list[Way]) -> None:
    assert join_ways(new_line_ways) == join_ways(new_line_ways, DEFAULT_JOIN_TOL_M)
    # 허용 오차가 0.44 m 보다 작으면 102 와 103 이 이어지지 않는다
    assert len(join_ways(new_line_ways, 0.1)) == 3


def test_geometry_join_does_not_mutate_input() -> None:
    ways = [_way(2, [C, B]), _way(1, [A, B])]
    snapshot = [list(w.points) for w in ways]
    join_ways(ways)
    assert [w.points for w in ways] == snapshot
    assert [w.id for w in ways] == [2, 1]


def test_geometry_join_negative_tol_raises() -> None:
    with pytest.raises(ValueError):
        join_ways([_way(1, [A, B])], tol_m=-1.0)


# -------------------------------------------------------------- length_m


def test_geometry_length_empty_and_short_lines() -> None:
    assert length_m([]) == 0.0
    assert length_m([[]]) == 0.0
    assert length_m([[A]]) == 0.0


def test_geometry_length_sums_segments() -> None:
    assert length_m([[A, B, C]]) == pytest.approx(2 * LON_001_M, abs=0.02)


def test_geometry_length_duplicate_points_add_nothing() -> None:
    assert length_m([[A, A, B, B]]) == length_m([[A, B]])


def test_geometry_length_ignores_gaps_between_lines() -> None:
    # A–B 와 C–D 사이의 틈(B–C)은 더하지 않는다
    assert length_m([[A, B], [C, D]]) == pytest.approx(2 * LON_001_M, abs=0.02)


# -------------------------------------------------------------- split_at


def test_geometry_split_no_cut_points_returns_copy() -> None:
    src = [[A, B], [C, D]]
    out = split_at(src, [], 10.0)
    assert out == [src]
    assert out[0] is not src
    assert out[0][0] is not src[0]


def test_geometry_split_empty_path_without_cuts() -> None:
    assert split_at([], [], 10.0) == [[]]


def test_geometry_split_empty_path_with_cut_raises() -> None:
    with pytest.raises(ValueError):
        split_at([], [A], 10.0)


def test_geometry_split_no_usable_segment_with_cut_raises() -> None:
    # 점이 0~1개인 선뿐이면 자를 선분이 없다
    with pytest.raises(ValueError):
        split_at([[], [A]], [A], 10.0)


def test_geometry_split_cut_beyond_tol_raises_with_coordinates() -> None:
    # 선에서 북쪽으로 약 111 m 떨어진 점 — 조용히 넘기지 않는다
    with pytest.raises(ValueError, match=r"37\.001.*131\.005") as excinfo:
        split_at([[A, B]], [(37.001, 131.005)], 50.0)
    assert "111" in str(excinfo.value)


def test_geometry_split_cut_exactly_at_tol_is_allowed() -> None:
    cut: LatLon = (37.001, 131.005)
    d = point_segment_dist_m(cut, A, B)
    assert len(split_at([[A, B]], [cut], d)) == 2
    with pytest.raises(ValueError):
        split_at([[A, B]], [cut], d - 0.001)


def test_geometry_split_one_bad_cut_among_many_raises() -> None:
    with pytest.raises(ValueError):
        split_at([[A, B, C]], [B, (37.5, 131.005)], 10.0)


def test_geometry_split_between_vertices_inserts_interpolated_point() -> None:
    # 선분 안쪽, 선에서 약 1.1 m 떨어진 점 — 수선의 발을 양쪽 조각에 넣는다
    out = split_at([[A, B]], [(37.00001, 131.004)], 5.0)
    assert len(out) == 2
    assert len(out[0]) == 1 and len(out[1]) == 1
    head, tail = out[0][0], out[1][0]
    assert head[0] == A and tail[-1] == B
    assert len(head) == 2 and len(tail) == 2
    foot = head[-1]
    assert foot == tail[0]
    assert foot[0] == pytest.approx(37.0, abs=1e-12)
    assert foot[1] == pytest.approx(131.004, abs=1e-9)


def test_geometry_split_at_vertex_does_not_duplicate_point() -> None:
    out = split_at([[A, B, C]], [B], 1.0)
    assert out == [[[A, B]], [[B, C]]]


def test_geometry_split_multiple_cuts_in_path_order() -> None:
    line = [A, B, C, D]
    expected = [[[A, B]], [[B, C]], [[C, D]]]
    assert split_at([line], [B, C], 1.0) == expected
    # 입력 순서는 결과에 영향을 주지 않는다
    assert split_at([line], [C, B], 1.0) == expected


def test_geometry_split_two_cuts_in_same_segment() -> None:
    out = split_at([[A, D]], [(37.0, 131.02), (37.0, 131.01)], 1.0)
    assert len(out) == 3
    assert [len(piece) for piece in out] == [1, 1, 1]
    first, second, third = out[0][0], out[1][0], out[2][0]
    assert first[0] == A and third[-1] == D
    assert first[-1] == second[0]
    assert second[-1] == third[0]
    assert first[-1][1] == pytest.approx(131.01, abs=1e-9)
    assert second[-1][1] == pytest.approx(131.02, abs=1e-9)


def test_geometry_split_piece_count_is_cuts_plus_one() -> None:
    cuts: list[LatLon] = [(37.0, 131.0 + i * 0.005) for i in range(1, 6)]
    out = split_at([[A, B, C, D]], cuts, 1.0)
    assert len(out) == len(cuts) + 1
    assert all(len(piece) == 1 for piece in out)


def test_geometry_split_at_path_start_and_end_gives_empty_pieces() -> None:
    assert split_at([[A, B]], [A], 1.0) == [[], [[A, B]]]
    assert split_at([[A, B]], [B], 1.0) == [[[A, B]], []]
    assert split_at([[A, B]], [A, B], 1.0) == [[], [[A, B]], []]


def test_geometry_split_same_spot_twice_gives_empty_middle_piece() -> None:
    assert split_at([[A, B, C]], [B, B], 1.0) == [[[A, B]], [], [[B, C]]]


def test_geometry_split_cut_beyond_line_end_within_tol_snaps_to_end() -> None:
    # 끝점에서 동쪽으로 약 0.9 m — 수선의 발이 선분 밖이라 끝점에서 자른다
    out = split_at([[A, B]], [(37.0, 131.01001)], 2.0)
    assert out == [[[A, B]], []]


def test_geometry_split_piece_keeps_gap_between_lines() -> None:
    # 조각 안에 원래 선 사이의 틈이 있으면 그 조각의 선이 여러 개다
    e: LatLon = (37.0, 131.04)
    f: LatLon = (37.0, 131.05)
    out = split_at([[A, B, C], [D, e, f]], [B, e], 1.0)
    assert out == [[[A, B]], [[B, C], [D, e]], [[e, f]]]


def test_geometry_split_skips_lines_with_fewer_than_two_points() -> None:
    out = split_at([[A], [A, B, C], []], [B], 1.0)
    assert out == [[[A, B]], [[B, C]]]


def test_geometry_split_tie_prefers_earlier_in_path() -> None:
    # 같은 선이 경로에 두 번 있으면 앞선 선에서 자른다
    mid: LatLon = (37.0, 131.005)
    out = split_at([[A, mid, B], [A, mid, B]], [mid], 1.0)
    assert out == [[[A, mid]], [[mid, B], [A, mid, B]]]


def test_geometry_split_duplicate_points_in_line() -> None:
    # 길이 0 인 선분이 있어도 나누지 못하는 일이 없어야 한다
    out = split_at([[A, A, B, B, C]], [B], 1.0)
    assert len(out) == 2
    assert out[0][0][0] == A and out[0][0][-1] == B
    assert out[1][0][0] == B and out[1][0][-1] == C
    assert length_m(out[0]) + length_m(out[1]) == pytest.approx(2 * LON_001_M, abs=0.02)


def test_geometry_split_lengths_sum_to_original() -> None:
    path = [[A, (37.001, 131.005), B, C], [D, (37.002, 131.04), (37.0, 131.05)]]
    cuts: list[LatLon] = [(37.0005, 131.0026), (37.0, 131.013), (37.001, 131.035)]
    out = split_at(path, cuts, 100.0)
    assert len(out) == 4
    total = sum(length_m(piece) for piece in out)
    assert total == pytest.approx(length_m(path), rel=1e-9)


def test_geometry_split_fixture_at_boundary_station(new_line_ways: list[Way]) -> None:
    # 가상선을 다솔(131.02)에서 자른다 — 뒤 조각에 103 나머지와 104 가 함께 들어간다
    path = join_ways(new_line_ways)
    out = split_at(path, [(37.0, 131.02)], 1.0)
    assert len(out) == 2
    assert out[0] == [[(37.0, 131.0), (37.0, 131.005), (37.0, 131.01), (37.0, 131.02)]]
    assert out[1] == [
        [(37.0, 131.02), (37.0, 131.020005), (37.001, 131.025), (37.0, 131.03)],
        [(37.0, 131.04), (37.0, 131.05)],
    ]
    assert length_m(out[0]) + length_m(out[1]) == pytest.approx(length_m(path), rel=1e-12)


def test_geometry_split_does_not_mutate_input() -> None:
    path = [[A, B, C], [D, (37.0, 131.04)]]
    cuts: list[LatLon] = [(37.0, 131.015), B]
    path_snapshot = [list(line) for line in path]
    cuts_snapshot = list(cuts)
    out = split_at(path, cuts, 1.0)
    assert path == path_snapshot
    assert cuts == cuts_snapshot
    for piece in out:
        for line in piece:
            assert all(line is not src for src in path)


def test_geometry_split_negative_tol_raises() -> None:
    with pytest.raises(ValueError):
        split_at([[A, B]], [A], -1.0)


# ---------------------------------------------------------------- one_direction

# 위도 0.0001도 = 11.12 m — 복선 두 선 사이 간격으로 쓴다
UP: list[LatLon] = [A, B, C]
DOWN: list[LatLon] = [(37.0001, 131.0), (37.0001, 131.01), (37.0001, 131.02)]


def test_geometry_one_direction_empty_and_single() -> None:
    assert one_direction([], 30.0) == []
    assert one_direction([UP], 30.0) == [UP]


def test_geometry_one_direction_drops_parallel_track() -> None:
    # 상·하행 두 선 — 앞선 것 하나만 남는다
    assert one_direction([UP, DOWN], 30.0) == [UP]


def test_geometry_one_direction_parallel_track_reversed_order() -> None:
    # 하행이 반대 방향으로 적혀 있어도 같은 묶음이다
    assert one_direction([UP, DOWN[::-1]], 30.0) == [UP]


def test_geometry_one_direction_keeps_longer_of_pair() -> None:
    # 길이가 다르면 긴 선을 남긴다 (짧은 선이 긴 선에 덮인다)
    short = DOWN[:2]
    assert one_direction([short, UP], 30.0) == [UP]


def test_geometry_one_direction_same_length_keeps_first() -> None:
    # 길이가 같으면 입력에서 앞선 선을 남긴다
    first = list(UP)
    second = list(UP)
    out = one_direction([first, second], 30.0)
    assert out == [UP]


def test_geometry_one_direction_keeps_far_track() -> None:
    # 허용 거리 밖의 나란한 선은 다른 선이다
    assert one_direction([UP, DOWN], 5.0) == [UP, DOWN]


def test_geometry_one_direction_keeps_branch() -> None:
    # 본선에서 갈라져 나가는 지선은 남는다 — 끝이 본선에서 멀다
    branch: list[LatLon] = [B, (37.005, 131.01)]
    assert one_direction([UP, DOWN, branch], 30.0) == [UP, branch]


def test_geometry_one_direction_track_split_in_two_pieces() -> None:
    # 하행이 두 토막으로 끊겨 있어도 둘 다 상행에 덮인다
    down_a = DOWN[:2]
    down_b = [(37.0001, 131.012), (37.0001, 131.02)]
    assert one_direction([UP, down_a, down_b], 30.0) == [UP]


def test_geometry_one_direction_unfolds_round_trip() -> None:
    # 두 선이 먼 끝에서 만나 왕복 한 선으로 이어진 경우 — 가는 쪽만 남긴다
    turn: LatLon = (37.00006, 131.0201)
    round_trip = [*UP, turn, *DOWN[::-1]]
    assert one_direction([round_trip], 30.0) == [[*UP, turn]]


def test_geometry_one_direction_unfolds_closed_ring_started_mid_track() -> None:
    # 양 끝에서 모두 만나 고리가 된 경우 — 씨앗이 선로 가운데여도 한 방향만 남는다
    ring = [B, C, *DOWN[::-1], A, B]
    out = one_direction([ring], 30.0)
    assert len(out) == 1
    assert length_m(out) == pytest.approx(2 * LON_001_M, rel=0.02)


def test_geometry_one_direction_keeps_real_loop() -> None:
    # 넓게 도는 진짜 순환선은 접지 않는다
    loop: list[LatLon] = [A, C, (37.01, 131.02), (37.01, 131.0), A]
    assert one_direction([loop], 30.0) == [loop]


def test_geometry_one_direction_ignores_short_lines_and_keeps_input() -> None:
    lines = [UP, [A], DOWN]
    snapshot = [list(line) for line in lines]
    out = one_direction(lines, 30.0)
    assert out == [UP]
    assert lines == snapshot
    assert out[0] is not UP


def test_geometry_one_direction_negative_tol_raises() -> None:
    with pytest.raises(ValueError):
        one_direction([UP], -1.0)
