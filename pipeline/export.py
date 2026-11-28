"""내보내기 — GeoJSON·JSON 을 바이트까지 같게 쓴다 (CONTRACT §6).

좌표를 (위도, 경도) 에서 GeoJSON 의 [경도, 위도] 로 바꾸고 반올림하는 일은 이 모듈만 한다.
시계·난수를 쓰지 않는다. 파일을 쓰는 것은 write_text_stable 뿐이다.
"""

from __future__ import annotations

import itertools
import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from pipeline.schema import LatLon, SectionGeometry

# 소수 5자리 ≈ 1.1 m
DEFAULT_PRECISION: Final[int] = 5


def round_coord(point: LatLon, precision: int = DEFAULT_PRECISION) -> list[float]:
    """(위도, 경도) 한 점을 GeoJSON 좌표 [경도, 위도] 로 바꾸고 반올림한다.

    Args:
        point: (위도, 경도).
        precision: 남길 소수 자릿수.

    Returns:
        [경도, 위도]. -0.0 은 0.0 으로 적는다.

    Raises:
        ValueError: 좌표가 유한한 수가 아닐 때.
    """
    lat, lon = point
    if not (math.isfinite(lat) and math.isfinite(lon)):
        raise ValueError(f"좌표가 유한한 수가 아니다: {point}")
    # 0.0 을 더해 -0.0 을 없앤다
    return [round(lon, precision) + 0.0, round(lat, precision) + 0.0]


def multiline_feature(
    lines: Sequence[Sequence[LatLon]],
    properties: Mapping[str, Any],
    *,
    precision: int = DEFAULT_PRECISION,
) -> dict[str, Any]:
    """선 여러 개를 MultiLineString feature 하나로 만든다.

    반올림한 뒤 이웃한 같은 좌표는 하나로 줄이고, 그래서 점이 2개 미만이 된 선은 버린다.
    선의 순서는 입력 그대로다.

    Args:
        lines: 선형, 좌표는 (위도, 경도).
        properties: feature 속성. 사본을 넣는다.
        precision: 좌표 소수 자릿수.

    Returns:
        GeoJSON Feature (dict).
    """
    coordinates: list[list[list[float]]] = []
    for line in lines:
        rounded: list[list[float]] = []
        for point in line:
            coord = round_coord(point, precision)
            if not rounded or rounded[-1] != coord:
                rounded.append(coord)
        if len(rounded) >= 2:
            coordinates.append(rounded)
    return {
        "type": "Feature",
        "properties": dict(properties),
        "geometry": {"type": "MultiLineString", "coordinates": coordinates},
    }


def point_feature(
    point: LatLon,
    properties: Mapping[str, Any],
    *,
    precision: int = DEFAULT_PRECISION,
) -> dict[str, Any]:
    """점 하나를 Point feature 로 만든다 (역 하나짜리 구간).

    Args:
        point: (위도, 경도).
        properties: feature 속성. 사본을 넣는다.
        precision: 좌표 소수 자릿수.

    Returns:
        GeoJSON Feature (dict). 좌표는 [경도, 위도].

    Raises:
        ValueError: 좌표가 유한한 수가 아닐 때.
    """
    return {
        "type": "Feature",
        "properties": dict(properties),
        "geometry": {"type": "Point", "coordinates": round_coord(point, precision)},
    }


def feature_collection(features: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """feature 목록을 FeatureCollection 으로 감싼다 (순서는 준 그대로)."""
    return {"type": "FeatureCollection", "features": list(features)}


def to_feature_collection(
    sections: Sequence[SectionGeometry], *, precision: int = DEFAULT_PRECISION
) -> dict[str, Any]:
    """구간 선형을 FeatureCollection 으로 만든다 (lines.json 의 구간과 1:1).

    Args:
        sections: 구간 선형.
        precision: 좌표 소수 자릿수.

    Returns:
        FeatureCollection. feature 속성은 line_id·section_id·geometry_kind,
        순서는 section_id 오름차순.

    Raises:
        ValueError: 같은 section_id 가 두 번 들어왔을 때.
    """
    ordered = sorted(sections, key=lambda s: s.ref.section_id)
    for before, after in itertools.pairwise(ordered):
        if before.ref.section_id == after.ref.section_id:
            raise ValueError(f"section_id 가 겹친다: {after.ref.section_id}")
    return feature_collection(
        [
            multiline_feature(
                s.lines,
                {
                    "line_id": s.ref.line_id,
                    "section_id": s.ref.section_id,
                    "geometry_kind": s.geometry_kind,
                },
                precision=precision,
            )
            for s in ordered
        ]
    )


def dumps_stable(obj: Any) -> str:  # noqa: ANN401 — JSON 으로 적을 수 있는 값이면 무엇이든
    """JSON 문자열로 바꾼다 — 같은 값이면 늘 같은 문자열.

    키 정렬, 구분자 고정(공백 없음), 한글 그대로, 끝에 줄바꿈 하나.

    Args:
        obj: JSON 으로 적을 값.

    Returns:
        JSON 문자열.

    Raises:
        ValueError: NaN·무한대가 들어 있을 때.
    """
    return (
        json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
        + "\n"
    )


def write_text_stable(path: Path, text: str) -> None:
    """문자열을 UTF-8 바이트 그대로 쓴다 (플랫폼 줄바꿈 변환 없음).

    Args:
        path: 쓸 경로. 상위 디렉토리가 없으면 만든다.
        text: 쓸 내용.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
