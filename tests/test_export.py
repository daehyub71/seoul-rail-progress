"""export 테스트 — GeoJSON·JSON 내보내기와 바이트 재현."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from pipeline.export import (
    dumps_stable,
    feature_collection,
    multiline_feature,
    point_feature,
    round_coord,
    to_feature_collection,
    write_text_stable,
)
from pipeline.schema import SectionGeometry, SectionRef


def test_export_round_coord_swaps_to_lon_lat_and_rounds() -> None:
    assert round_coord((37.123456789, 131.987654321)) == [131.98765, 37.12346]
    assert round_coord((37.123456789, 131.987654321), precision=3) == [131.988, 37.123]


def test_export_round_coord_has_no_negative_zero() -> None:
    assert json.dumps(round_coord((-0.0000001, -0.0000001))) == "[0.0, 0.0]"


@pytest.mark.parametrize("point", [(float("nan"), 1.0), (1.0, float("inf"))])
def test_export_round_coord_rejects_non_finite(point: tuple[float, float]) -> None:
    with pytest.raises(ValueError):
        round_coord(point)


def test_export_multiline_feature_shape() -> None:
    feature = multiline_feature(
        [[(37.0, 131.0), (37.0, 131.01)], [(37.1, 131.0), (37.2, 131.0)]], {"name": "가상선"}
    )
    assert feature == {
        "type": "Feature",
        "properties": {"name": "가상선"},
        "geometry": {
            "type": "MultiLineString",
            "coordinates": [[[131.0, 37.0], [131.01, 37.0]], [[131.0, 37.1], [131.0, 37.2]]],
        },
    }


def test_export_multiline_feature_drops_points_merged_by_rounding() -> None:
    # 반올림하면 같은 점이 되는 이웃은 하나로, 그래서 점이 1개만 남는 선은 버린다
    feature = multiline_feature(
        [
            [(37.0, 131.0), (37.000001, 131.000001), (37.0, 131.01)],
            [(37.5, 131.5), (37.500001, 131.5)],
        ],
        {},
    )
    assert feature["geometry"]["coordinates"] == [[[131.0, 37.0], [131.01, 37.0]]]


def test_export_multiline_feature_copies_properties() -> None:
    props = {"name": "x"}
    feature = multiline_feature([[(37.0, 131.0), (37.0, 131.01)]], props)
    props["name"] = "y"
    assert feature["properties"] == {"name": "x"}


def test_export_feature_collection() -> None:
    assert feature_collection([]) == {"type": "FeatureCollection", "features": []}


def test_export_to_feature_collection_sorts_by_section_id() -> None:
    line = [[(37.0, 131.0), (37.0, 131.01)]]
    fc = to_feature_collection(
        [
            SectionGeometry(SectionRef("l1", "s2"), line, "approx"),
            SectionGeometry(SectionRef("l1", "s1"), line, "osm"),
        ]
    )
    assert [f["properties"] for f in fc["features"]] == [
        {"line_id": "l1", "section_id": "s1", "geometry_kind": "osm"},
        {"line_id": "l1", "section_id": "s2", "geometry_kind": "approx"},
    ]


def test_export_to_feature_collection_rejects_duplicate_section_id() -> None:
    line = [[(37.0, 131.0), (37.0, 131.01)]]
    with pytest.raises(ValueError, match="s1"):
        to_feature_collection(
            [
                SectionGeometry(SectionRef("l1", "s1"), line, "osm"),
                SectionGeometry(SectionRef("l2", "s1"), line, "osm"),
            ]
        )


def test_export_dumps_stable_sorts_keys_and_keeps_korean() -> None:
    text = dumps_stable({"b": 1, "a": {"나": [1.5, 2], "가": None}})
    assert text == '{"a":{"가":null,"나":[1.5,2]},"b":1}\n'
    assert dumps_stable({"a": 1, "b": 2}) == dumps_stable({"b": 2, "a": 1})


def test_export_dumps_stable_rejects_nan() -> None:
    with pytest.raises(ValueError):
        dumps_stable({"a": float("nan")})


def test_export_write_text_stable_bytes(tmp_path: Path) -> None:
    path = tmp_path / "deep" / "dir" / "a.json"
    write_text_stable(path, "가\n나\n")
    first = path.read_bytes()
    assert first == "가\n나\n".encode()
    write_text_stable(path, "가\n나\n")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == hashlib.sha256(first).hexdigest()


def test_export_point_feature_shape() -> None:
    properties = {"line_id": "line-a", "section_id": "line-a-2", "geometry_kind": "point"}
    feature = point_feature((37.1234567, 131.7654321), properties)
    assert feature == {
        "type": "Feature",
        "properties": properties,
        "geometry": {"type": "Point", "coordinates": [131.76543, 37.12346]},
    }
    assert feature["properties"] is not properties


def test_export_point_feature_rejects_non_finite() -> None:
    with pytest.raises(ValueError):
        point_feature((float("nan"), 131.0), {})
