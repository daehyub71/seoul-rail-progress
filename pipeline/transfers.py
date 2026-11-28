"""환승역 대조 — 신규 역과 기존 역을 이름 정규화 + 거리 임계로 맞춘다 (CONTRACT §4).

거리는 geometry 의 dist_m·project_on_segment 를 쓴다 (계약 §3 의 공식).

load_existing_stations 만 파일을 읽는다. 나머지는 순수 함수다.
"""

from __future__ import annotations

import csv
import math
import re
import unicodedata
from collections.abc import Sequence
from pathlib import Path

from pipeline.geometry import dist_m, project_on_segment
from pipeline.schema import LatLon, MatchedBy, Station, Transfer

# 가장 안쪽 괄호 한 쌍 (반각·전각). 겹친 괄호는 되풀이해 지운다.
_PAREN_RE = re.compile(r"[(（][^()（）]*[)）]")
_STATION_SUFFIX = "역"
# 기존 역 CSV 의 lines 열에서 노선 이름을 가르는 글자
_LINES_SEPARATOR = "·"
# 기존 역 CSV 에서 읽는 열
_CSV_COLUMNS = ("station", "line", "lines", "lat", "lng")
# matched_by 정렬 순위 — name 이 distance 보다 앞
_MATCH_RANK: dict[MatchedBy, int] = {"name": 0, "distance": 1}


def _check_max_m(max_m: float) -> None:
    if not math.isfinite(max_m) or max_m < 0:
        raise ValueError(f"max_m 은 0 이상의 유한한 수여야 한다: {max_m}")


def normalize_station_name(name: str) -> str:
    """역 이름을 대조용으로 정규화한다.

    순서: ① 유니코드 NFC ② 괄호와 그 안의 글자를 지움(반각·전각, 겹친 괄호 포함)
    ③ 모든 공백을 지움 ④ 영문은 소문자로 ⑤ 끝의 "역" 한 글자를 지움
    (지우면 빈 문자열이 되는 경우는 그대로 둠).

    Args:
        name: 원본에 적힌 역 이름.

    Returns:
        대조용 이름. 예: "다솔역(가상대입구)" → "다솔", " 나루 역 " → "나루", "역" → "역".
        괄호 부기뿐이거나 공백뿐인 이름은 빈 문자열이 된다.
    """
    text = unicodedata.normalize("NFC", name)
    while True:
        stripped = _PAREN_RE.sub("", text)
        if stripped == text:
            break
        text = stripped
    text = "".join(ch for ch in text if not ch.isspace())
    text = text.lower()
    if len(text) > len(_STATION_SUFFIX) and text.endswith(_STATION_SUFFIX):
        text = text[: -len(_STATION_SUFFIX)]
    return text


def _normalized_or_raise(station: Station, role: str) -> str:
    key = normalize_station_name(station.name)
    if not key:
        raise ValueError(f"{role} 역 이름이 정규화하면 비어 있다: {station.name!r}")
    return key


def match_transfers(
    new_stations: Sequence[Station], existing_stations: Sequence[Station], max_m: float
) -> list[Transfer]:
    """신규 역마다 max_m 안에 있는 기존 역을 찾아 환승 목록을 만든다 (CONTRACT §4.1).

    거리 안의 기존 역 줄을 정규화한 이름으로 묶고, 묶음마다 Transfer 하나를 만든다.
    거리 밖의 역은 이름이 같아도 대상이 아니다(다른 곳의 같은 이름).
    연결 노선에서 신규 역 자신의 노선을 빼고 나서 비면 환승으로 치지 않는다.
    matched_by 가 "distance" 인 것은 이름이 달라 사람이 봐야 하는 후보다.

    Args:
        new_stations: 신규 역. lines 는 그 역이 속한 신규 노선 이름.
        existing_stations: 기존 역 줄. 같은 이름이 여러 줄 있어도 된다.
        max_m: 환승으로 볼 최대 거리(m), 이 값까지 포함.

    Returns:
        환승 목록. 순서는 신규 역 입력 순서 → "name" 먼저 → distance_m 오름차순
        → existing_station 오름차순.

    Raises:
        ValueError: max_m 이 음수이거나 유한하지 않을 때, 또는 정규화하면 이름이
            비는 역이 있을 때.
    """
    _check_max_m(max_m)
    existing_keys = [_normalized_or_raise(s, "기존") for s in existing_stations]

    result: list[Transfer] = []
    for new in new_stations:
        new_key = _normalized_or_raise(new, "신규")
        own_lines = set(new.lines)
        # 정규화한 이름 → (가장 가까운 거리, 그 좌표, 노선 합집합). dict 는 넣은 순서를 지킨다.
        groups: dict[str, tuple[float, LatLon, set[str]]] = {}
        for key, existing in zip(existing_keys, existing_stations, strict=True):
            distance = dist_m(new.at, existing.at)
            if distance > max_m:
                continue
            found = groups.get(key)
            if found is None:
                groups[key] = (distance, existing.at, set(existing.lines))
                continue
            best_distance, best_at, lines = found
            lines.update(existing.lines)
            # 거리가 같으면 입력에서 앞선 줄을 그대로 둔다
            if distance < best_distance:
                groups[key] = (distance, existing.at, lines)
            else:
                groups[key] = (best_distance, best_at, lines)

        matched: list[Transfer] = []
        for key, (distance, at, lines) in groups.items():
            other_lines = tuple(sorted(lines - own_lines))
            if not other_lines:
                continue
            matched.append(
                Transfer(
                    new_station=new.name,
                    existing_station=key,
                    lines=other_lines,
                    distance_m=distance,
                    matched_by="name" if key == new_key else "distance",
                    at=at,
                )
            )
        matched.sort(key=lambda t: (_MATCH_RANK[t.matched_by], t.distance_m, t.existing_station))
        result.extend(matched)
    return result


def stations_near_line(
    lines: Sequence[Sequence[LatLon]], stations: Sequence[Station], max_m: float
) -> list[Station]:
    """선형에서 max_m 안에 있는 역을 경로 순서로 돌려준다.

    역에서 선형의 모든 선분까지 거리 가운데 가장 짧은 값으로 판단한다.
    입력 Station 객체를 그대로 돌려주며 묶지 않고 중복도 그대로 둔다.

    Args:
        lines: 선형. 리스트 순서가 경로 순서다. 점이 2개 미만인 선은 무시한다.
        stations: 살펴볼 역.
        max_m: 선형에서 떨어져도 되는 최대 거리(m), 이 값까지 포함.

    Returns:
        가까운 역. 순서는 가장 가까운 자리의 경로 순서(선 번호 → 선분 번호 → 선분 안 위치),
        같으면 입력 순서. 선형이 비어 있으면 빈 리스트.

    Raises:
        ValueError: max_m 이 음수이거나 유한하지 않을 때.
    """
    _check_max_m(max_m)
    # (선 번호, 선분 번호, 선분 안 위치, 입력 순서, 역)
    found: list[tuple[int, int, float, int, Station]] = []
    for order, station in enumerate(stations):
        best: tuple[float, int, int, float] | None = None
        for line_index, line in enumerate(lines):
            for seg_index in range(len(line) - 1):
                distance, t = project_on_segment(station.at, line[seg_index], line[seg_index + 1])
                # 거리가 같으면 경로에서 앞선 자리를 그대로 둔다
                if best is None or distance < best[0]:
                    best = (distance, line_index, seg_index, t)
        if best is not None and best[0] <= max_m:
            found.append((best[1], best[2], best[3], order, station))
    found.sort(key=lambda item: item[:4])
    return [item[4] for item in found]


def load_existing_stations(path: str | Path) -> list[Station]:
    """기존 역 CSV(station_coords_canonical.csv 모양)를 읽어 Station 목록으로 만든다.

    읽기만 한다. 쓰는 열은 station·lines(없으면 line)·lat·lng 이고,
    lines 열은 "3호선·8호선" 처럼 가운뎃점으로 이어져 있어 노선 이름으로 가른다.
    줄 순서는 파일 순서 그대로다. 같은 이름의 역이 여러 줄이어도 묶지 않는다
    (묶는 일은 match_transfers 가 한다).

    Args:
        path: CSV 경로. UTF-8, BOM 이 있어도 된다.

    Returns:
        기존 역 목록, 파일 순서.

    Raises:
        FileNotFoundError: 파일이 없을 때.
        ValueError: 필요한 열이 없거나, 역 이름·노선이 비었거나, 좌표가 수가 아닐 때.
            메시지에 파일의 행 번호가 들어간다.
    """
    stations: list[Station] = []
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in _CSV_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"기존 역 CSV 에 열이 없다: {', '.join(missing)}")
        for row in reader:
            row_no = reader.line_num
            name = (row["station"] or "").strip()
            if not name:
                raise ValueError(f"{row_no}행: station 이 비어 있다")
            raw_lines = (row["lines"] or "").strip() or (row["line"] or "").strip()
            line_names = tuple(
                part.strip() for part in raw_lines.split(_LINES_SEPARATOR) if part.strip()
            )
            if not line_names:
                raise ValueError(f"{row_no}행: 노선(lines·line)이 비어 있다 ({name})")
            try:
                lat = float(row["lat"] or "")
                lon = float(row["lng"] or "")
            except ValueError as exc:
                raise ValueError(
                    f"{row_no}행: 좌표가 수가 아니다 "
                    f"({name}: lat={row['lat']!r}, lng={row['lng']!r})"
                ) from exc
            if not (math.isfinite(lat) and math.isfinite(lon)):
                raise ValueError(f"{row_no}행: 좌표가 유한한 수가 아니다 ({name})")
            stations.append(Station(name, lat, lon, line_names))
    return stations
