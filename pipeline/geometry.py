"""선형 기하 — 거리, 단순화, way 잇기, 한 방향 고르기, 구간 경계에서 자르기.

모두 순수 함수다. 입출력·네트워크·시계·난수를 쓰지 않고, 입력을 고치지 않으며,
같은 입력이면 순서까지 같은 출력을 낸다. 좌표는 (위도, 경도)이고 함수 안에서 반올림하지 않는다.
동작 규칙의 기준은 docs/CONTRACT.md §3 이다.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from pipeline.schema import DEFAULT_JOIN_TOL_M, EARTH_RADIUS_M, LatLon, Way

# 자르는 자리: (선 번호, 선분 번호, 선분 안 위치 0~1, 수선의 발 좌표)
_Cut = tuple[int, int, float, LatLon]


def dist_m(a: LatLon, b: LatLon) -> float:
    """두 점 사이 거리를 등장방형 근사로 구한다.

    Args:
        a: 첫 점 (위도, 경도).
        b: 둘째 점 (위도, 경도).

    Returns:
        거리(m). 같은 점이면 0.0 이고 a·b 를 바꿔도 값이 같다.
    """
    x = math.radians(b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    y = math.radians(b[0] - a[0])
    return EARTH_RADIUS_M * math.hypot(x, y)


def project_on_segment(p: LatLon, a: LatLon, b: LatLon) -> tuple[float, float]:
    """점 p 에서 선분 a–b 까지의 거리와 수선의 발 위치를 구한다.

    p 를 원점으로 한 평면 투영에서 계산한다. point_segment_dist_m 과 거리 값이 같고,
    경로 순서를 따질 때 쓰는 선분 안 위치를 함께 돌려준다.

    Args:
        p: 거리를 잴 점.
        a: 선분의 한 끝.
        b: 선분의 다른 끝.

    Returns:
        (거리 m, 선분 안 위치 t). t 는 0(a)~1(b)로 잘라 낸 값이다.
    """
    k = math.cos(math.radians(p[0])) * EARTH_RADIUS_M
    ax = math.radians(a[1] - p[1]) * k
    ay = math.radians(a[0] - p[0]) * EARTH_RADIUS_M
    bx = math.radians(b[1] - p[1]) * k
    by = math.radians(b[0] - p[0]) * EARTH_RADIUS_M
    dx = bx - ax
    dy = by - ay
    den = dx * dx + dy * dy
    if den == 0.0:
        # 길이 0 인 선분 — a 까지 거리
        return math.hypot(ax, ay), 0.0
    t = min(1.0, max(0.0, -(ax * dx + ay * dy) / den))
    return math.hypot(ax + t * dx, ay + t * dy), t


def point_segment_dist_m(p: LatLon, a: LatLon, b: LatLon) -> float:
    """점에서 선분까지 가장 짧은 거리를 구한다.

    Args:
        p: 거리를 잴 점.
        a: 선분의 한 끝.
        b: 선분의 다른 끝.

    Returns:
        거리(m). 수선의 발이 선분 밖이면 가까운 끝점까지 거리, a 와 b 가 같으면 a 까지 거리.
    """
    return project_on_segment(p, a, b)[0]


def simplify(points: Sequence[LatLon], tol_m: float) -> list[LatLon]:
    """Douglas–Peucker 로 점을 줄인다.

    첫 점과 끝 점은 늘 남기고, 남는 점은 입력 순서 그대로다.
    긴 way 에서 재귀 한도에 걸리지 않도록 스택으로 돈다.

    Args:
        points: 선을 이루는 점.
        tol_m: 허용 오차(m). 선분에서 이보다 멀리 벗어난 점만 남긴다.

    Returns:
        단순화한 새 리스트. 점이 3개 미만이거나 tol_m 이 0 이하이면 입력의 사본.
    """
    n = len(points)
    if n < 3 or tol_m <= 0:
        return list(points)
    keep = [False] * n
    keep[0] = True
    keep[n - 1] = True
    stack: list[tuple[int, int]] = [(0, n - 1)]
    while stack:
        first, last = stack.pop()
        far_index = -1
        far_dist = tol_m
        for i in range(first + 1, last):
            d = point_segment_dist_m(points[i], points[first], points[last])
            if d > far_dist:
                far_dist = d
                far_index = i
        if far_index >= 0:
            keep[far_index] = True
            stack.append((first, far_index))
            stack.append((far_index, last))
    return [p for p, kept in zip(points, keep, strict=True) if kept]


def _pick_next(
    anchor: LatLon, ways: Sequence[Way], used: Sequence[bool], tol_m: float, *, at_tail: bool
) -> tuple[int, bool] | None:
    """선의 끝점(anchor)에 붙일 way 를 고른다.

    ways 는 id 오름차순이어야 한다. 거리가 가장 짧은 것, 같으면 id 가 작은 것을 고른다.

    Returns:
        (ways 안의 번호, 뒤집어 붙여야 하는지). 후보가 없으면 None.
    """
    best: tuple[int, bool] | None = None
    best_dist = math.inf
    for i, way in enumerate(ways):
        if used[i]:
            continue
        d_start = dist_m(anchor, way.points[0])
        d_end = dist_m(anchor, way.points[-1])
        if at_tail:
            # 끝쪽에는 way 의 시작이 닿아야 그대로 붙는다
            d, flip = (d_start, False) if d_start <= d_end else (d_end, True)
        else:
            # 앞쪽에는 way 의 끝이 닿아야 그대로 붙는다
            d, flip = (d_end, False) if d_end <= d_start else (d_start, True)
        if d <= tol_m and d < best_dist:
            best = (i, flip)
            best_dist = d
    return best


def join_ways(ways: Sequence[Way], tol_m: float = DEFAULT_JOIN_TOL_M) -> list[list[LatLon]]:
    """끝점이 허용 오차 안에서 만나는 way 를 이어 긴 선으로 만든다.

    id 가 가장 작은 안 쓴 way 를 씨앗으로 삼아(씨앗은 뒤집지 않는다) 끝쪽을 먼저,
    다음에 앞쪽을 늘린다.
    후보가 여럿이면 거리가 가장 짧은 것, 같으면 id 가 작은 것을 붙이고 필요하면 뒤집는다.
    이음 점의 좌표가 정확히 같으면 하나만 남기고, 허용 오차 안에서 다르면 둘 다 남긴다.
    way 안의 점(중복 점 포함)은 건드리지 않는다. 태그는 보지 않는다.

    갈라지는 곳(분기)에서는 위 규칙으로 하나만 이어지고 나머지는 따로 선이 된다.

    복선(나란한 두 way)은 끝점이 서로 허용 오차 밖이면 이어지지 않고 선 두 개로 나온다.
    이 함수는 둘을 하나로 합치지 않으므로 length_m 에 결과를 통째로 넘기면 길이가 두 배가 된다.
    노선 길이를 잴 때는 한 방향의 선만 넘긴다(length_m 참고). 두 선이 양 끝에서 만나면
    하나의 왕복 선으로 이어지므로, 한 방향의 way 만 고르는 일은 호출하는 쪽이 먼저 해야 한다.

    Args:
        ways: 이을 way. 점이 2개 미만인 것은 버린다. 입력 순서는 결과에 영향을 주지 않는다.
        tol_m: 끝점이 만난다고 보는 거리(m).

    Returns:
        이어 붙인 선 목록, 씨앗 id 오름차순. 빈 입력이면 빈 리스트.

    Raises:
        ValueError: tol_m 이 음수일 때.
    """
    if tol_m < 0:
        raise ValueError(f"tol_m 은 0 이상이어야 한다: {tol_m}")
    usable = sorted((w for w in ways if len(w.points) >= 2), key=lambda w: w.id)
    used = [False] * len(usable)
    lines: list[list[LatLon]] = []
    for seed_index, seed in enumerate(usable):
        if used[seed_index]:
            continue
        used[seed_index] = True
        line = list(seed.points)
        # 끝쪽 늘리기
        while (picked := _pick_next(line[-1], usable, used, tol_m, at_tail=True)) is not None:
            index, flip = picked
            used[index] = True
            pts = usable[index].points[::-1] if flip else usable[index].points
            line.extend(pts[1:] if pts[0] == line[-1] else pts)
        # 앞쪽 늘리기
        while (picked := _pick_next(line[0], usable, used, tol_m, at_tail=False)) is not None:
            index, flip = picked
            used[index] = True
            pts = usable[index].points[::-1] if flip else usable[index].points
            line[:0] = pts[:-1] if pts[-1] == line[0] else pts
        lines.append(line)
    return lines


def _dist_to_lines_m(p: LatLon, lines: Sequence[Sequence[LatLon]]) -> float:
    """점에서 선 여러 개까지 가장 짧은 거리. 선분이 하나도 없으면 무한대."""
    best = math.inf
    for line in lines:
        for i in range(len(line) - 1):
            d = point_segment_dist_m(p, line[i], line[i + 1])
            if d < best:
                best = d
    return best


def _farthest_index(points: Sequence[LatLon], origin: LatLon) -> int:
    """origin 에서 가장 먼 점의 번호. 거리가 같으면 앞선 번호."""
    best_index = 0
    best_dist = -1.0
    for i, point in enumerate(points):
        d = dist_m(origin, point)
        if d > best_dist:
            best_dist = d
            best_index = i
    return best_index


def _unfold(line: Sequence[LatLon], tol_m: float) -> list[LatLon]:
    """왕복으로 이어진 선(시작과 끝이 tol_m 안)을 한 방향으로 편다. 아니면 사본."""
    if len(line) < 3 or dist_m(line[0], line[-1]) > tol_m:
        return list(line)
    tip_a = _farthest_index(line, line[0])
    tip_b = _farthest_index(line, line[tip_a])
    first, last = min(tip_a, tip_b), max(tip_a, tip_b)
    if first == last:
        return list(line)
    kept = list(line[first : last + 1])
    # 나머지(끝을 지나 처음으로 돌아오는 쪽)가 남긴 쪽과 나란해야 왕복이다
    rest = [*line[last:], *line[: first + 1]]
    if all(_dist_to_lines_m(p, [kept]) <= tol_m for p in rest):
        return kept
    return list(line)


def one_direction(lines: Sequence[Sequence[LatLon]], tol_m: float) -> list[list[LatLon]]:
    """복선(상·하행 두 선)에서 한 방향의 대표선만 남긴다 (CONTRACT §3.3).

    join_ways 결과는 상·하행이 따로 나오거나, 두 선이 끝에서 만나 왕복 한 선으로 이어져 있다.
    ① 시작과 끝이 tol_m 안인 선은 양 끝점(서로 가장 먼 두 꼭짓점) 사이의 한쪽만 남긴다 —
    나머지 쪽의 모든 꼭짓점이 남긴 쪽에서 tol_m 안일 때만(넓게 도는 순환선은 그대로 둔다).
    ② 긴 선부터 보면서, 모든 꼭짓점이 이미 남긴 선들에서 tol_m 안인 선은 버린다
    (나란한 반대 방향 선, 끊겨 있는 반대 방향 선의 토막). 길이가 같으면 입력에서 앞선 선이 남는다.

    갈라져 나가는 지선은 끝이 본선에서 멀어 남는다. 좌표는 고치지 않는다(두 선의 가운데를
    새로 만들지 않고 실제 한쪽 선로를 그대로 쓴다).

    Args:
        lines: 한 노선의 선들 (join_ways 결과). 점이 2개 미만인 선은 버린다.
        tol_m: 같은 선로 묶음으로 보는 거리(m).

    Returns:
        남긴 선의 새 리스트, 입력 순서.

    Raises:
        ValueError: tol_m 이 음수일 때.
    """
    if tol_m < 0:
        raise ValueError(f"tol_m 은 0 이상이어야 한다: {tol_m}")
    unfolded = [_unfold(line, tol_m) for line in lines if len(line) >= 2]
    order = sorted(range(len(unfolded)), key=lambda i: (-length_m([unfolded[i]]), i))
    kept_indexes: list[int] = []
    for index in order:
        kept = [unfolded[k] for k in kept_indexes]
        if kept and all(_dist_to_lines_m(p, kept) <= tol_m for p in unfolded[index]):
            continue
        kept_indexes.append(index)
    return [unfolded[i] for i in sorted(kept_indexes)]


def _locate(lines: Sequence[Sequence[LatLon]], cut: LatLon, tol_m: float) -> _Cut:
    """자를 점에서 가장 가까운 경로 위 자리를 찾는다. 거리가 같으면 경로에서 앞선 자리."""
    best: _Cut | None = None
    best_dist = math.inf
    for line_index, line in enumerate(lines):
        for seg_index in range(len(line) - 1):
            a = line[seg_index]
            b = line[seg_index + 1]
            d, t = project_on_segment(cut, a, b)
            if d < best_dist:
                best_dist = d
                if t <= 0.0:
                    foot = a
                elif t >= 1.0:
                    foot = b
                else:
                    foot = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
                best = (line_index, seg_index, t, foot)
    if best is None:
        raise ValueError(f"자를 선분이 없다: 자를 점 ({cut[0]}, {cut[1]})")
    if best_dist > tol_m:
        raise ValueError(
            f"자를 점 ({cut[0]}, {cut[1]}) 이 선형에서 {best_dist:.2f} m 떨어져 있다 "
            f"(허용 {tol_m} m)"
        )
    return best


def split_at(
    points_lines: Sequence[Sequence[LatLon]], cut_points: Sequence[LatLon], tol_m: float
) -> list[list[list[LatLon]]]:
    """경로를 구간 경계 좌표에서 잘라 조각으로 나눈다.

    points_lines 를 주어진 순서대로 이어진 하나의 경로로 본다. 자를 점마다 경로에서 가장 가까운
    자리(선분 위 수선의 발)를 찾아, 그 좌표를 앞 조각의 끝 점과 뒤 조각의 첫 점으로 넣는다.
    자리가 원래 꼭짓점과 정확히 같으면 겹쳐 넣지 않는다.

    결과는 늘 자를 점 수 + 1개 조각이고 경로 순서다(cut_points 의 입력 순서와 무관).
    자른 뒤 점이 2개 미만인 선은 버리므로, 경로의 맨 앞·맨 끝에서 자르거나 같은 자리를 두 번
    자르면 그 조각은 빈 리스트다. 조각 안에 원래 선 사이의 틈이 있으면 그 조각의 선이 여러 개다.
    입력에 있던 점 2개 미만인 선도 결과에 넣지 않는다.

    Args:
        points_lines: 경로를 이루는 선들, 경로 순서대로.
        cut_points: 자를 좌표(구간 경계 역). 비어 있으면 경로 전체의 사본 한 조각.
        tol_m: 자를 점이 선형에서 떨어져 있어도 되는 거리(m).

    Returns:
        조각 목록. 조각마다 선의 목록이다.

    Raises:
        ValueError: 자를 점이 선형에서 tol_m 보다 멀 때(메시지에 좌표와 거리), 자를 점이 있는데
            쓸 수 있는 선분이 없을 때, tol_m 이 음수일 때.
    """
    if tol_m < 0:
        raise ValueError(f"tol_m 은 0 이상이어야 한다: {tol_m}")
    cuts = sorted((_locate(points_lines, c, tol_m) for c in cut_points), key=lambda c: c[:3])
    pieces: list[list[list[LatLon]]] = []
    piece: list[list[LatLon]] = []
    next_cut = 0
    for line_index, line in enumerate(points_lines):
        if len(line) < 2:
            continue
        buf: list[LatLon] = [line[0]]
        # buf 의 마지막 점이 방금 넣은 수선의 발인지 — 같은 좌표의 꼭짓점을 겹쳐 넣지 않으려고 본다
        last_is_foot = False
        for seg_index in range(len(line) - 1):
            while next_cut < len(cuts) and cuts[next_cut][:2] == (line_index, seg_index):
                foot = cuts[next_cut][3]
                next_cut += 1
                if foot != buf[-1]:
                    buf.append(foot)
                if len(buf) >= 2:
                    piece.append(buf)
                pieces.append(piece)
                piece = []
                buf = [foot]
                last_is_foot = True
            vertex = line[seg_index + 1]
            if not (last_is_foot and buf[-1] == vertex):
                buf.append(vertex)
            last_is_foot = False
        if len(buf) >= 2:
            piece.append(buf)
    pieces.append(piece)
    return pieces


def length_m(lines: Sequence[Sequence[LatLon]]) -> float:
    """선 길이의 합을 구한다.

    선마다 이웃한 점 사이 거리를 더한다. 선과 선 사이의 틈은 더하지 않는다.

    넘겨받은 선을 모두 더하므로, 복선(나란한 두 선)을 함께 넘기면 길이가 두 배로 나온다.
    이 함수는 나란한 선을 알아보지 않는다. 노선·구간 길이를 잴 때는 호출하는 쪽이
    한 방향의 선만 골라 넘긴다 — 예: join_ways 결과에서 한 선만 `length_m(lines[:1])`.

    Args:
        lines: 길이를 잴 선들.

    Returns:
        길이의 합(m). 빈 입력이거나 점이 1개 이하인 선은 0.0.
    """
    total = 0.0
    for line in lines:
        for i in range(len(line) - 1):
            total += dist_m(line[i], line[i + 1])
    return total
