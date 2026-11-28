"""main 테스트 — 원본 응답에서 산출물 4개를 만들고 바이트까지 재현되는지."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from pipeline.main import (
    OUTPUT_FILES,
    build_existing,
    build_meta,
    build_new_osm,
    build_outputs,
    build_stations,
    main,
)
from pipeline.overpass import parse_ways

NODES: list[dict[str, Any]] = [
    {
        "type": "node",
        "id": 13,
        "lat": 37.0003,
        "lon": 131.0201,
        "tags": {"railway": "station", "name": "다솔"},
    },
    {
        "type": "node",
        "id": 12,
        "lat": 37.0003,
        "lon": 131.0201,
        "tags": {"railway": "station", "name": "다솔"},
    },
    {
        "type": "node",
        "id": 11,
        "lat": 36.99,
        "lon": 131.02,
        "tags": {"railway": "halt", "name": "가온"},
    },
    {
        "type": "node",
        "id": 21,
        "lat": 37.0000004,
        "lon": 131.03,
        "tags": {"construction:railway": "station", "name": "마루", "opening_date": "2030"},
    },
    {
        "type": "node",
        "id": 22,
        "lat": 37.0,
        "lon": 131.05,
        "tags": {"proposed:railway": "station", "name": "108"},
    },
]
EXTRA_WAYS: list[dict[str, Any]] = [
    {
        "type": "way",
        "id": 201,
        "tags": {"waterway": "river", "name": "한강"},
        "geometry": [{"lat": 36.98, "lon": 131.0}, {"lat": 36.98, "lon": 131.05}],
    },
    {
        "type": "way",
        "id": 202,
        "tags": {"railway": "rail", "name": "경부선"},
        "geometry": [{"lat": 36.97, "lon": 131.0}, {"lat": 36.97, "lon": 131.05}],
    },
    # 신규 노선으로 치지 않는 것: 이름 없음, 차량기지선
    {
        "type": "way",
        "id": 203,
        "tags": {"railway": "construction"},
        "geometry": [{"lat": 36.96, "lon": 131.0}, {"lat": 36.96, "lon": 131.05}],
    },
    {
        "type": "way",
        "id": 204,
        "tags": {"railway": "construction", "name": "가상기지선"},
        "geometry": [{"lat": 36.95, "lon": 131.0}, {"lat": 36.95, "lon": 131.05}],
    },
    {
        "type": "way",
        "id": 205,
        "tags": {
            "railway": "proposed",
            "name": "수도권광역급행철도씨선",
            "opening_date": "2030-06",
        },
        "geometry": [{"lat": 36.94, "lon": 131.0}, {"lat": 36.94, "lon": 131.05}],
    },
]


@pytest.fixture
def raw(overpass_raw: dict[str, Any]) -> dict[str, Any]:
    """픽스처 way 6개에 역 node·강·제외 대상 way 를 더한 원본."""
    return {
        "osm3s": {"timestamp_osm_base": "2026-11-28T02:01:04Z"},
        "elements": [*overpass_raw["elements"], *EXTRA_WAYS, *NODES],
    }


def _props(fc: dict[str, Any]) -> list[dict[str, Any]]:
    return [f["properties"] for f in fc["features"]]


# ---------------------------------------------------------------------- new_osm
def test_main_new_osm_groups_by_name_kind_opening(raw: dict[str, Any]) -> None:
    fc = build_new_osm(parse_ways(raw["elements"]))
    assert _props(fc) == [
        {"name": "GTX-C", "osm_kind": "proposed", "osm_opening_date": "2030-06"},
        {"name": "가상선", "osm_kind": "construction", "osm_opening_date": "2028"},
        {"name": "가상선", "osm_kind": "construction", "osm_opening_date": "2030"},
        {"name": "가상선", "osm_kind": "proposed", "osm_opening_date": None},
        {"name": "가상지선", "osm_kind": "proposed", "osm_opening_date": None},
    ]


def test_main_new_osm_joins_and_simplifies(raw: dict[str, Any]) -> None:
    fc = build_new_osm(parse_ways(raw["elements"]))
    by_key = {
        (p["name"], p["osm_opening_date"]): f
        for p, f in zip(_props(fc), fc["features"], strict=True)
    }
    # way 101 + 102(뒤집음) 가 하나로 이어지고, 직선 위의 가운데 점은 단순화로 빠진다
    assert by_key[("가상선", "2028")]["geometry"] == {
        "type": "MultiLineString",
        "coordinates": [[[131.0, 37.0], [131.02, 37.0]]],
    }
    # 굽은 점(북쪽으로 111 m)은 남고 좌표는 5자리로 반올림된다 (131.020005 → 131.02)
    assert by_key[("가상선", "2030")]["geometry"]["coordinates"] == [
        [[131.02, 37.0], [131.025, 37.001], [131.03, 37.0]]
    ]


def test_main_new_osm_skips_operating_and_river_ways(raw: dict[str, Any]) -> None:
    names = {p["name"] for p in _props(build_new_osm(parse_ways(raw["elements"])))}
    assert names == {"GTX-C", "가상선", "가상지선"}


# --------------------------------------------------------------------- existing
def test_main_existing_groups_lines_then_river(raw: dict[str, Any]) -> None:
    fc = build_existing(parse_ways(raw["elements"]))
    assert _props(fc) == [
        {"kind": "line", "name": "1호선"},
        {"kind": "line", "name": "기타 철도"},
        {"kind": "river", "name": "한강"},
    ]
    assert fc["features"][0]["geometry"]["coordinates"] == [[[131.0, 36.97], [131.05, 36.97]]]


def test_main_existing_empty() -> None:
    assert build_existing([]) == {"type": "FeatureCollection", "features": []}


# --------------------------------------------------------------------- stations
def test_main_stations_sorted_deduped_rounded(raw: dict[str, Any]) -> None:
    assert build_stations(raw["elements"]) == {
        "existing": [
            {"name": "가온", "lat": 36.99, "lon": 131.02},
            {"name": "다솔", "lat": 37.0003, "lon": 131.0201},
        ],
        "new": [
            {
                "name": "108",
                "lat": 37.0,
                "lon": 131.05,
                "osm_kind": "proposed",
                "osm_opening_date": None,
            },
            {
                "name": "마루",
                "lat": 37.0,
                "lon": 131.03,
                "osm_kind": "construction",
                "osm_opening_date": "2030",
            },
        ],
    }


# ------------------------------------------------------------------------- meta
def test_main_meta_has_as_of_and_osm_attribution(raw: dict[str, Any]) -> None:
    outputs = build_outputs(raw, "2026-11-28")
    meta = outputs["meta.json"]
    assert meta["as_of"] == "2026-11-28"
    assert "OpenStreetMap" in meta["osm"]["attribution"]
    assert "ODbL" in meta["osm"]["license"]
    assert meta["osm"]["timestamp_osm_base"] == "2026-11-28T02:01:04Z"
    assert meta["counts"] == {
        "existing_lines": 2,
        "existing_stations": 2,
        "new_lines": 3,
        "new_osm_sections": 5,
        "new_stations": 2,
        "rivers": 1,
    }
    assert meta["coordinate_precision"] == 5


def test_main_meta_without_osm_timestamp() -> None:
    meta = build_meta({"elements": []}, "2026-11-28", {"new_lines": 0})
    assert meta["osm"]["timestamp_osm_base"] is None


def test_main_build_outputs_files_and_bad_as_of(raw: dict[str, Any]) -> None:
    assert tuple(sorted(build_outputs(raw, "2026-11-28"))) == tuple(sorted(OUTPUT_FILES))
    for bad in ["2026-13-01", "20261128", "오늘", ""]:
        with pytest.raises(ValueError):
            build_outputs(raw, bad)
    with pytest.raises(ValueError):
        build_outputs({"version": 0.6}, "2026-11-28")


def test_main_build_outputs_does_not_mutate_input(raw: dict[str, Any]) -> None:
    before = copy.deepcopy(raw)
    build_outputs(raw, "2026-11-28")
    assert raw == before


# -------------------------------------------------------------------------- CLI
def _run(
    raw: dict[str, Any], tmp_path: Path, name: str, as_of: str = "2026-11-28"
) -> dict[str, str]:
    raw_path = tmp_path / f"{name}.json"
    raw_path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / name
    assert main(["--raw", str(raw_path), "--as-of", as_of, "--out", str(out)]) == 0
    assert sorted(p.name for p in out.iterdir()) == sorted(OUTPUT_FILES)
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in out.iterdir()}


def test_main_cli_is_byte_reproducible(raw: dict[str, Any], tmp_path: Path) -> None:
    first = _run(raw, tmp_path, "a")
    second = _run(raw, tmp_path, "b")
    assert first == second


def test_main_cli_output_does_not_depend_on_element_order(
    raw: dict[str, Any], tmp_path: Path
) -> None:
    reversed_raw = {**raw, "elements": list(reversed(raw["elements"]))}
    assert _run(raw, tmp_path, "a") == _run(reversed_raw, tmp_path, "b")


def test_main_cli_as_of_only_changes_meta(raw: dict[str, Any], tmp_path: Path) -> None:
    # 기준일은 인자로만 들어간다 — 현재 시각을 쓰지 않으므로 meta.json 만 달라진다
    first = _run(raw, tmp_path, "a", "2026-11-28")
    second = _run(raw, tmp_path, "b", "2026-12-28")
    assert {k for k in first if first[k] != second[k]} == {"meta.json"}


def test_main_cli_output_format(raw: dict[str, Any], tmp_path: Path) -> None:
    _run(raw, tmp_path, "a")
    text = (tmp_path / "a" / "new_osm.geojson").read_text(encoding="utf-8")
    assert text.endswith("}\n") and "\n" not in text[:-1]
    assert "가상선" in text and ", " not in text
    assert json.loads(text)["type"] == "FeatureCollection"


def test_main_cli_rejects_bad_as_of(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--raw", str(tmp_path / "x.json"), "--as-of", "2026-11-31", "--out", str(tmp_path)])
    assert exc.value.code == 2


def test_main_cli_missing_raw_returns_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "--raw",
            str(tmp_path / "none.json"),
            "--as-of",
            "2026-11-28",
            "--out",
            str(tmp_path / "o"),
        ]
    )
    assert code == 1
    assert "none.json" in capsys.readouterr().err
    assert not (tmp_path / "o").exists()


def test_main_cli_fetch_saves_raw_then_builds(raw: dict[str, Any], tmp_path: Path) -> None:
    # --fetch: 받기 함수를 가짜로 바꿔 네트워크 없이 확인한다
    queries: list[str] = []

    def fake_fetch(query: str) -> dict[str, Any]:
        queries.append(query)
        return raw

    out, raw_dir = tmp_path / "out", tmp_path / "raw"
    argv = ["--fetch", "--as-of", "2026-11-28", "--out", str(out), "--raw-dir", str(raw_dir)]
    assert main(argv, fetch=fake_fetch) == 0
    assert len(queries) == 1 and queries[0].startswith("[out:json]")
    assert json.loads((raw_dir / "overpass-2026-11-28.json").read_text(encoding="utf-8")) == raw
    assert sorted(p.name for p in out.iterdir()) == sorted(OUTPUT_FILES)


# ------------------------------------------------------------------ 독립 검증에서 더한 것
def _tiny_way(way_id: int, tags: dict[str, str]) -> dict[str, Any]:
    # 좌표를 5자리로 반올림하면 한 점이 되는 way (약 0.1 m)
    return {
        "type": "way",
        "id": way_id,
        "tags": tags,
        "geometry": [{"lat": 37.0, "lon": 131.0}, {"lat": 37.000001, "lon": 131.0}],
    }


def test_main_new_osm_drops_feature_without_geometry() -> None:
    ways = parse_ways([_tiny_way(1, {"railway": "construction", "name": "점선"})])  # type: ignore[list-item]
    assert build_new_osm(ways)["features"] == []


def test_main_existing_drops_feature_without_geometry() -> None:
    ways = parse_ways(
        [
            _tiny_way(1, {"railway": "subway", "name": "6호선"}),  # type: ignore[list-item]
            _tiny_way(2, {"waterway": "river", "name": "한강"}),  # type: ignore[list-item]
        ]
    )
    assert build_existing(ways)["features"] == []
