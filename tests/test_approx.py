"""approx 모듈 테스트 — OSM 에 없는 구간의 개략 선형 (CONTRACT §5)."""

from __future__ import annotations

import pytest

from pipeline.approx import approx_line
from pipeline.schema import LatLon


def test_approx_joins_waypoints_in_given_order() -> None:
    # 준 순서 그대로 — 정렬하거나 가까운 순으로 바꾸지 않는다
    waypoints: list[LatLon] = [(37.0, 131.02), (37.0, 131.0), (37.01, 131.01)]
    assert approx_line(waypoints) == waypoints


def test_approx_adds_no_points() -> None:
    # 곡선으로 다듬거나 사이 점을 넣지 않는다
    waypoints: list[LatLon] = [(37.0, 131.0), (37.5, 131.5)]
    assert approx_line(waypoints) == [(37.0, 131.0), (37.5, 131.5)]


def test_approx_zero_waypoints_raises() -> None:
    with pytest.raises(ValueError, match="2"):
        approx_line([])


def test_approx_one_waypoint_raises() -> None:
    with pytest.raises(ValueError, match="2"):
        approx_line([(37.0, 131.0)])


def test_approx_collapses_adjacent_duplicates() -> None:
    waypoints: list[LatLon] = [(37.0, 131.0), (37.0, 131.0), (37.0, 131.01), (37.0, 131.01)]
    assert approx_line(waypoints) == [(37.0, 131.0), (37.0, 131.01)]


def test_approx_all_same_waypoints_raises() -> None:
    # 줄인 뒤 점이 1개면 선이 아니다
    with pytest.raises(ValueError):
        approx_line([(37.0, 131.0), (37.0, 131.0), (37.0, 131.0)])


def test_approx_keeps_non_adjacent_duplicates() -> None:
    # 되돌아오는 경로는 그대로 둔다 — 이웃한 것만 줄인다
    waypoints: list[LatLon] = [(37.0, 131.0), (37.0, 131.01), (37.0, 131.0)]
    assert approx_line(waypoints) == waypoints


def test_approx_does_not_round_coordinates() -> None:
    waypoints: list[LatLon] = [(37.123456789, 131.987654321), (37.2, 131.1)]
    assert approx_line(waypoints) == waypoints


def test_approx_returns_new_list_and_keeps_input() -> None:
    waypoints: list[LatLon] = [(37.0, 131.0), (37.0, 131.0), (37.0, 131.01)]
    before = list(waypoints)
    result = approx_line(waypoints)
    assert waypoints == before
    assert result is not waypoints


def test_approx_accepts_tuple_sequence() -> None:
    assert approx_line(((37.0, 131.0), (37.0, 131.01))) == [(37.0, 131.0), (37.0, 131.01)]


def test_approx_non_finite_coordinate_raises() -> None:
    with pytest.raises(ValueError):
        approx_line([(37.0, 131.0), (float("nan"), 131.01)])
