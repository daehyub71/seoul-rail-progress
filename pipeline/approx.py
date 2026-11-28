"""개략 선형 — OSM 에 없는 구간을 경유 좌표로 이어 그린다 (SPEC F8, CONTRACT §5).

순수 함수만 둔다. 이 선으로 만든 구간의 geometry_kind 는 "approx" 다.
거리 계산이 필요 없어 geometry 모듈을 쓰지 않는다.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from pipeline.schema import LatLon

# 선 하나가 되려면 필요한 점 수
_MIN_POINTS = 2


def approx_line(waypoints: Sequence[LatLon]) -> list[LatLon]:
    """경유 좌표를 준 순서 그대로 직선으로 이은 선을 돌려준다.

    곡선으로 다듬거나 사이 점을 넣지 않는다 — 개략임을 숨기지 않기 위해서다.
    이웃한 같은 좌표는 하나로 줄인다(떨어져 있는 같은 좌표는 그대로 둔다).
    좌표를 반올림하지 않고, 입력을 고치지 않는다.

    Args:
        waypoints: 경유 좌표 (위도, 경도), 경로 순서대로.

    Returns:
        이웃 중복을 줄인 좌표 리스트(새 리스트). 점 2개 이상.

    Raises:
        ValueError: 좌표가 유한한 수가 아니거나, 줄인 뒤 점이 2개 미만일 때
            (경유 좌표가 0개·1개이거나 모두 같은 좌표).
    """
    line: list[LatLon] = []
    for index, (lat, lon) in enumerate(waypoints):
        if not (math.isfinite(lat) and math.isfinite(lon)):
            raise ValueError(f"경유 좌표 {index}번이 유한한 수가 아니다: ({lat}, {lon})")
        point: LatLon = (lat, lon)
        if line and line[-1] == point:
            continue
        line.append(point)
    if len(line) < _MIN_POINTS:
        raise ValueError(
            f"개략 선형은 서로 다른 경유 좌표가 {_MIN_POINTS}개 이상 있어야 한다 "
            f"(입력 {len(waypoints)}개, 이웃 중복을 줄인 뒤 {len(line)}개)"
        )
    return line
