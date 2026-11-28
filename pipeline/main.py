"""선형 파이프라인 실행 — Overpass 원본에서 public/data 산출물 4개를 만든다.

    venv/bin/python -m pipeline.main --raw data/raw/overpass-2026-11-28.json --as-of 2026-11-28

산출물:
    existing.geojson — 운영 노선(이름으로 묶음)과 한강
    new_osm.geojson  — OSM 의 공사·계획 선형 (노선 이름 × OSM 태그 × OSM 개통 표기)
    stations.json    — 운영 역과 공사·계획 역 (OSM node)
    meta.json        — 기준일, OSM 출처 표기, 개수

new_osm.geojson 의 osm_kind·osm_opening_date 는 OSM 커뮤니티 표기이며 단서일 뿐이다.
등급·단계·개통 목표는 data/lines.json(M2)에서 공식 출처로 정한다.

기준일은 인자로만 받는다. 현재 시각을 쓰지 않으므로 같은 입력이면 바이트까지 같은 출력이다.
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Final

from pipeline import overpass
from pipeline.export import (
    DEFAULT_PRECISION,
    dumps_stable,
    feature_collection,
    multiline_feature,
    write_text_stable,
)
from pipeline.geometry import join_ways, simplify
from pipeline.naming import (
    EXISTING_LINE_GROUPS,
    OTHER_EXISTING_LINE,
    existing_line_name,
    new_line_name,
)
from pipeline.schema import LatLon, OverpassElement, Way

OUTPUT_FILES: Final[tuple[str, ...]] = (
    "existing.geojson",
    "new_osm.geojson",
    "stations.json",
    "meta.json",
)
DEFAULT_OUT_DIR: Final[str] = "public/data"
DEFAULT_RAW_DIR: Final[str] = "data/raw"

# 단순화 허용 오차(m) — 바탕인 운영 노선·강은 거칠게, 신규 노선은 곱게
SIMPLIFY_EXISTING_M: Final[float] = 12.0
SIMPLIFY_RIVER_M: Final[float] = 40.0
SIMPLIFY_NEW_M: Final[float] = 6.0

_OPERATING_RAILWAY: Final[frozenset[str]] = frozenset({"subway", "rail", "light_rail"})
# 공사가 계획보다 앞
_NEW_KIND_ORDER: Final[dict[str, int]] = {"construction": 0, "proposed": 1}

OSM_ATTRIBUTION: Final[str] = "© OpenStreetMap contributors"
OSM_LICENSE: Final[str] = "ODbL 1.0"
OSM_LICENSE_URL: Final[str] = "https://opendatacommons.org/licenses/odbl/1-0/"
OSM_COPYRIGHT_URL: Final[str] = "https://www.openstreetmap.org/copyright"
OSM_NOTE: Final[str] = (
    "선형과 역 위치는 OpenStreetMap 에서 받았다. osm_kind·osm_opening_date 는 "
    "OSM 커뮤니티 표기이며 공식 단계·개통 목표가 아니다."
)


def _joined(ways: Sequence[Way], tol_m: float) -> list[list[LatLon]]:
    # way 를 잇고 선마다 단순화한다 (잇기 → 단순화 순서)
    return [simplify(line, tol_m) for line in join_ways(ways)]


def _with_geometry(features: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    # 반올림 뒤 선이 하나도 남지 않은 feature 는 뺀다 (그릴 것이 없는데 개수에만 잡힌다)
    return [f for f in features if f["geometry"]["coordinates"]]


def build_existing(ways: Sequence[Way]) -> dict[str, Any]:
    """운영 노선과 한강을 FeatureCollection 으로 만든다.

    운영 선로(railway=subway·rail·light_rail)를 naming.existing_line_name 으로 묶어
    노선마다 feature 하나(kind="line"), 강(waterway 태그)은 이름마다 feature 하나(kind="river").

    Args:
        ways: 원본의 way 전부.

    Returns:
        FeatureCollection. 순서는 EXISTING_LINE_GROUPS 순 → "기타 철도" → 강(이름 오름차순).
        way 가 없는 묶음과, 좌표를 반올림한 뒤 선이 남지 않는 묶음은 넣지 않는다.
    """
    by_line: dict[str, list[Way]] = {}
    by_river: dict[str, list[Way]] = {}
    for way in ways:
        if "waterway" in way.tags:
            by_river.setdefault(way.tags.get("name", "").strip(), []).append(way)
        elif way.tags.get("railway") in _OPERATING_RAILWAY:
            by_line.setdefault(existing_line_name(way.tags.get("name")), []).append(way)
    features: list[dict[str, Any]] = []
    for label in [*(label for label, _ in EXISTING_LINE_GROUPS), OTHER_EXISTING_LINE]:
        if label in by_line:
            lines = _joined(by_line[label], SIMPLIFY_EXISTING_M)
            features.append(multiline_feature(lines, {"kind": "line", "name": label}))
    for name in sorted(by_river):
        lines = _joined(by_river[name], SIMPLIFY_RIVER_M)
        features.append(multiline_feature(lines, {"kind": "river", "name": name}))
    return feature_collection(_with_geometry(features))


def build_new_osm(ways: Sequence[Way]) -> dict[str, Any]:
    """OSM 의 공사·계획 선형을 FeatureCollection 으로 만든다.

    railway=construction·proposed way 를 (노선 이름, OSM 태그, OSM 개통 표기)로 묶고
    묶음마다 이어서 feature 하나로 만든다. 노선 이름은 naming.new_line_name 으로 정리하고,
    노선으로 치지 않는 way(이름 없음·차량기지선·역 이름)는 뺀다.

    Args:
        ways: 원본의 way 전부.

    Returns:
        FeatureCollection. feature 속성은 name, osm_kind("construction"·"proposed"),
        osm_opening_date(OSM 에 적힌 그대로, 없으면 None).
        순서는 이름 → 공사 먼저 → 개통 표기 오름차순(없는 것이 뒤).
        좌표를 반올림한 뒤 선이 남지 않는 묶음은 넣지 않는다.
    """
    groups: dict[tuple[str, str, str | None], list[Way]] = {}
    for way in ways:
        kind = way.tags.get("railway")
        if kind not in _NEW_KIND_ORDER:
            continue
        name = new_line_name(way.tags.get("name"))
        if name is None:
            continue
        opening = way.tags.get("opening_date", "").strip() or None
        groups.setdefault((name, kind, opening), []).append(way)

    def order(key: tuple[str, str, str | None]) -> tuple[str, int, bool, str]:
        name, kind, opening = key
        return (name, _NEW_KIND_ORDER[kind], opening is None, opening or "")

    return feature_collection(
        _with_geometry(
            [
                multiline_feature(
                    _joined(groups[key], SIMPLIFY_NEW_M),
                    {"name": key[0], "osm_kind": key[1], "osm_opening_date": key[2]},
                )
                for key in sorted(groups, key=order)
            ]
        )
    )


def build_stations(elements: Sequence[OverpassElement]) -> dict[str, Any]:
    """운영 역과 공사·계획 역을 정리한다.

    좌표를 반올림한 뒤 내용이 똑같은 줄은 하나로 줄인다. 같은 이름이라도 좌표가 다르면
    그대로 둔다(환승역은 OSM 에 노선마다 node 가 따로 있다).

    Args:
        elements: Overpass 응답의 elements.

    Returns:
        {"existing": [{name, lat, lon}], "new": [{name, lat, lon, osm_kind, osm_opening_date}]}.
        둘 다 이름 → 위도 → 경도 오름차순.
    """
    existing = {
        (s.name, round(s.lat, DEFAULT_PRECISION), round(s.lon, DEFAULT_PRECISION))
        for s in overpass.parse_stations(elements)
    }
    new = {
        (
            s.name,
            round(s.lat, DEFAULT_PRECISION),
            round(s.lon, DEFAULT_PRECISION),
            kind,
            opening or "",
        )
        for s, kind, opening in overpass.parse_planned_stations(elements)
    }
    return {
        "existing": [{"name": n, "lat": la, "lon": lo} for n, la, lo in sorted(existing)],
        "new": [
            {"name": n, "lat": la, "lon": lo, "osm_kind": k, "osm_opening_date": o or None}
            for n, la, lo, k, o in sorted(new)
        ],
    }


def build_meta(raw: dict[str, Any], as_of: str, counts: dict[str, int]) -> dict[str, Any]:
    """meta.json 내용을 만든다.

    Args:
        raw: Overpass 응답 (osm3s.timestamp_osm_base 를 읽는다. 없으면 None).
        as_of: 기준일 "YYYY-MM-DD". 인자로 받은 값을 그대로 적는다.
        counts: 산출물 개수.

    Returns:
        기준일, OSM 출처 표기(ODbL), 좌표 자릿수, 단순화 허용 오차, 개수.
    """
    osm3s = raw.get("osm3s")
    osm_base = osm3s.get("timestamp_osm_base") if isinstance(osm3s, dict) else None
    return {
        "as_of": as_of,
        "osm": {
            "attribution": OSM_ATTRIBUTION,
            "license": OSM_LICENSE,
            "license_url": OSM_LICENSE_URL,
            "copyright_url": OSM_COPYRIGHT_URL,
            "note": OSM_NOTE,
            "timestamp_osm_base": osm_base if isinstance(osm_base, str) else None,
        },
        "coordinate_precision": DEFAULT_PRECISION,
        "simplify_tol_m": {
            "existing": SIMPLIFY_EXISTING_M,
            "river": SIMPLIFY_RIVER_M,
            "new": SIMPLIFY_NEW_M,
        },
        "counts": dict(counts),
    }


def _check_as_of(as_of: str) -> str:
    # "YYYY-MM-DD" 모양의 실제 날짜만 받는다
    try:
        parsed = datetime.date.fromisoformat(as_of)
    except ValueError as exc:
        raise ValueError(f"기준일은 YYYY-MM-DD 여야 한다: {as_of!r}") from exc
    if parsed.isoformat() != as_of:
        raise ValueError(f"기준일은 YYYY-MM-DD 여야 한다: {as_of!r}")
    return as_of


def build_outputs(raw: dict[str, Any], as_of: str) -> dict[str, Any]:
    """Overpass 응답에서 산출물 4개의 내용을 만든다 (파일을 쓰지 않는다).

    Args:
        raw: Overpass 응답 (elements 리스트 필수). 고치지 않는다.
        as_of: 기준일 "YYYY-MM-DD".

    Returns:
        파일 이름(OUTPUT_FILES) → JSON 으로 적을 값.

    Raises:
        ValueError: 기준일 모양이 틀렸거나 응답에 elements 가 없을 때.
    """
    _check_as_of(as_of)
    elements = raw.get("elements")
    if not isinstance(elements, list):
        raise ValueError("Overpass 응답에 elements 리스트가 없다")
    ways = overpass.parse_ways(elements)
    existing = build_existing(ways)
    new_osm = build_new_osm(ways)
    stations = build_stations(elements)
    kinds = [f["properties"]["kind"] for f in existing["features"]]
    counts = {
        "existing_lines": kinds.count("line"),
        "rivers": kinds.count("river"),
        "new_lines": len({f["properties"]["name"] for f in new_osm["features"]}),
        "new_osm_sections": len(new_osm["features"]),
        "existing_stations": len(stations["existing"]),
        "new_stations": len(stations["new"]),
    }
    return {
        "existing.geojson": existing,
        "new_osm.geojson": new_osm,
        "stations.json": stations,
        "meta.json": build_meta(raw, as_of, counts),
    }


def _as_of_arg(value: str) -> str:
    try:
        return _check_as_of(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="pipeline.main", description="Overpass 원본에서 public/data 산출물을 만든다."
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--raw", type=Path, help="이미 받아 둔 Overpass 응답 JSON")
    source.add_argument(
        "--fetch",
        action="store_true",
        help=f"Overpass 에서 새로 받아 {DEFAULT_RAW_DIR}/overpass-<기준일>.json 에 저장한 뒤 쓴다",
    )
    parser.add_argument("--as-of", required=True, type=_as_of_arg, help="기준일 YYYY-MM-DD")
    parser.add_argument("--out", type=Path, default=Path(DEFAULT_OUT_DIR), help="산출물 디렉토리")
    parser.add_argument(
        "--raw-dir", type=Path, default=Path(DEFAULT_RAW_DIR), help="--fetch 저장 위치"
    )
    return parser.parse_args(argv)


def main(
    argv: Sequence[str] | None = None,
    *,
    fetch: Callable[[str], dict[str, Any]] | None = None,
) -> int:
    """명령줄 진입점.

    Args:
        argv: 인자 목록. None 이면 sys.argv.
        fetch: --fetch 때 질의문을 받아 응답을 돌려주는 함수. None 이면 overpass.fetch.
            테스트에서 가짜로 바꾼다.

    Returns:
        종료 코드. 0 은 성공, 1 은 입력을 읽지 못했거나 내용이 틀렸을 때.
    """
    args = _parse_args(argv)
    try:
        if args.fetch:
            query = overpass.build_query(overpass.CAPITAL_BBOX)
            raw = (fetch or overpass.fetch)(query)
            saved = overpass.save_raw(raw, args.raw_dir / f"overpass-{args.as_of}.json")
            print(f"원본 저장: {saved}")
        else:
            with args.raw.open(encoding="utf-8") as f:
                raw = json.load(f)
            if not isinstance(raw, dict):
                raise ValueError("Overpass 응답의 최상위가 객체가 아니다")
        outputs = build_outputs(raw, args.as_of)
    except (OSError, ValueError, overpass.OverpassError) as exc:
        print(f"실패: {exc}", file=sys.stderr)
        return 1
    for name in OUTPUT_FILES:
        text = dumps_stable(outputs[name])
        write_text_stable(args.out / name, text)
        print(f"{args.out / name}: {len(text.encode('utf-8')):,} bytes")
    for key, value in sorted(outputs["meta.json"]["counts"].items()):
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
