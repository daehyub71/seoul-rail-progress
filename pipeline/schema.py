"""파이프라인 공유 타입.

geometry·transfers·approx·overpass·export 가 모두 이 타입만 주고받는다.
함수 시그니처와 동작 규칙은 docs/CONTRACT.md 에 있다.
이 파일을 고칠 때는 CONTRACT.md 도 함께 고친다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal, NotRequired, TypeAlias, TypedDict

# 좌표는 항상 (위도, 경도) 순서의 십진 도(WGS84)다.
# GeoJSON 의 [경도, 위도] 로 바꾸는 일은 export 만 한다.
LatLon: TypeAlias = tuple[float, float]
# 끊기지 않은 선 하나 (점 2개 이상)
Line: TypeAlias = list[LatLon]
# 선 여러 개 — 한 구간·한 노선의 선형. 순서가 경로 순서다.
MultiLine: TypeAlias = list[Line]

# 구간 선형의 종류 — lines.json 의 geometry_kind 와 같은 값 (SPEC §5)
#   osm: OSM 선형에서 얻은 구간 선형 / osm-partial: OSM 선이 구간의 일부만 덮어 덮은 만큼만 그린 것
#   osm-line: OSM 노선 전체 선형만 있고 구간으로 자르지 못함
#   approx: 경유 좌표를 이은 개략 선형 (SPEC F8)
#   point: 역 하나짜리 구간(시점=종점)의 역 좌표 한 점 / none: 선형 없음(지도에 그리지 않는다)
GeometryKind: TypeAlias = Literal["osm", "osm-partial", "osm-line", "approx", "point", "none"]
# 환승 대조 근거: 정규화한 이름이 같음 / 이름은 다르고 거리만 가까움
MatchedBy: TypeAlias = Literal["name", "distance"]

# 거리 계산에 쓰는 지구 반지름(m). geometry 의 모든 거리 함수가 이 값을 쓴다.
EARTH_RADIUS_M: Final[float] = 6_371_000.0
# join_ways 의 기본 끝점 허용 오차(m)
DEFAULT_JOIN_TOL_M: Final[float] = 1.0


@dataclass(frozen=True, slots=True)
class Way:
    """OSM way 하나.

    Attributes:
        id: OSM way id.
        tags: OSM 태그 (예: railway, name, opening_date).
        points: way 를 이루는 좌표, OSM 에 적힌 순서 그대로.
    """

    id: int
    tags: dict[str, str]
    points: list[LatLon]


@dataclass(frozen=True, slots=True)
class Station:
    """역 하나 (신규·기존 공통).

    기존 역 CSV 는 역·노선마다 한 줄이므로 같은 이름의 Station 이 여러 개 있을 수 있다.

    Attributes:
        name: 원본에 적힌 역 이름 (정규화 전).
        lat: 위도.
        lon: 경도.
        lines: 이 역이 속한 노선 이름들. 모르면 빈 튜플.
    """

    name: str
    lat: float
    lon: float
    lines: tuple[str, ...] = ()

    @property
    def at(self) -> LatLon:
        """역 좌표를 (위도, 경도) 로 돌려준다."""
        return (self.lat, self.lon)


@dataclass(frozen=True, slots=True)
class SectionRef:
    """구간 식별자 — data/lines.json 의 노선 id 와 구간 id.

    구간 id 는 파일 전체에서 유일하다. GeoJSON feature 의 section_id 와 1:1 로 대응한다 (PLAN §4).

    Attributes:
        line_id: lines.json 의 노선 id.
        section_id: lines.json 의 구간 id.
    """

    line_id: str
    section_id: str


@dataclass(frozen=True, slots=True)
class SectionGeometry:
    """구간 하나의 선형 — export 가 GeoJSON feature 하나로 내보내는 단위.

    Attributes:
        ref: 구간 식별자.
        lines: 구간 선형. 경로 순서대로.
        geometry_kind: osm·osm-partial 이면 실제 선형, approx 이면 개략 선형.
            osm-line(노선 공유)·point(점)·none(선형 없음)인 구간은 이 타입으로 만들지 않는다.
    """

    ref: SectionRef
    lines: MultiLine
    geometry_kind: GeometryKind


@dataclass(frozen=True, slots=True)
class Transfer:
    """신규 역이 기존 역과 만나는 환승 하나.

    Attributes:
        new_station: 신규 역 이름 (원본 그대로).
        existing_station: 기존 역 이름 (정규화한 이름).
        lines: 연결되는 기존 노선 이름, 오름차순. 신규 역 자신의 노선은 빠져 있다.
        distance_m: 신규 역과 기존 역 사이 거리(m). 같은 이름의 기존 역이 여럿이면 가장 가까운 값.
        matched_by: 대조 근거.
        at: 가장 가까운 기존 역의 좌표 — 지도에 환승 표시를 찍는 자리.
    """

    new_station: str
    existing_station: str
    lines: tuple[str, ...]
    distance_m: float
    matched_by: MatchedBy
    at: LatLon


class OverpassPoint(TypedDict):
    """Overpass `out geom` 응답의 좌표 하나."""

    lat: float
    lon: float


class OverpassElement(TypedDict):
    """Overpass 응답의 element 하나 (node 또는 way).

    node 는 lat·lon 을, way 는 geometry 를 가진다.
    """

    type: Literal["node", "way", "relation"]
    id: int
    tags: NotRequired[dict[str, str]]
    lat: NotRequired[float]
    lon: NotRequired[float]
    geometry: NotRequired[list[OverpassPoint]]
