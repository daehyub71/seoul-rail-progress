"""lines.json 검증기(노선 → 구간) 테스트."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from pipeline import lines_schema
from pipeline.lines_schema import (
    main,
    tier_label,
    tier_of,
    validate,
    validate_osm_names,
    validate_section_features,
)


def _section(**over: object) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "line-a-1",
        "from": "가람",
        "to": "나루",
        "kind": "광역철도",
        "stage": 5,
        "target_open": "2029-12",
        "sources": [{"title": "가상 고시", "url": "https://example.org/a"}],
        "as_of": "2026-11-28",
        "geometry_kind": "none",
    }
    base.update(over)
    return base


def _doc(*sections: dict[str, Any]) -> dict[str, Any]:
    return {
        "lines": [
            {
                "id": "line-a",
                "name": "가상선",
                "videos": [],
                "sections": list(sections) if sections else [_section()],
            }
        ]
    }


def _has(errors: list[str], needle: str) -> bool:
    return any(needle in e for e in errors)


def test_lines_schema_valid_doc_has_no_errors() -> None:
    assert validate(_doc()) == []


@pytest.mark.parametrize(
    ("stage", "tier"),
    [(1, 3), (2, 3), (3, 2), (4, 2), (5, 1), (6, 1), (7, None)],
)
def test_lines_schema_tier_of(stage: int, tier: int | None) -> None:
    assert tier_of(stage) == tier


@pytest.mark.parametrize("stage", [0, 8, -1])
def test_lines_schema_tier_of_rejects_out_of_range(stage: int) -> None:
    with pytest.raises(ValueError):
        tier_of(stage)


def test_lines_schema_tier_label() -> None:
    assert [tier_label(s) for s in (1, 3, 5, 7)] == ["구상", "확정 계획", "공사 중", "개통"]


@pytest.mark.parametrize("stage", [0, 8, "5", 5.0, True, None])
def test_lines_schema_stage_must_be_int_1_to_7(stage: object) -> None:
    assert _has(validate(_doc(_section(stage=stage))), "stage")


@pytest.mark.parametrize("stage", [1, 7])
def test_lines_schema_stage_bounds_ok(stage: int) -> None:
    assert validate(_doc(_section(stage=stage))) == []


@pytest.mark.parametrize("value", ["2029", "2029-01", "2029-12", None])
def test_lines_schema_target_open_ok(value: str | None) -> None:
    assert validate(_doc(_section(target_open=value))) == []


@pytest.mark.parametrize(
    "value", ["2029-13", "2029-00", "2029-1", "2029-12-01", "29", "미정", "", 2029, "2029년"]
)
def test_lines_schema_target_open_bad(value: object) -> None:
    assert _has(validate(_doc(_section(target_open=value))), "target_open")


def test_lines_schema_target_open_key_required() -> None:
    section = _section()
    del section["target_open"]
    assert _has(validate(_doc(section)), "target_open")


def test_lines_schema_sources_need_one() -> None:
    assert _has(validate(_doc(_section(sources=[]))), "sources")
    section = _section()
    del section["sources"]
    assert _has(validate(_doc(section)), "sources")


@pytest.mark.parametrize(
    "url", ["ftp://example.org/a", "example.org/a", "", "http://", "javascript:alert(1)", 3]
)
def test_lines_schema_source_url_must_be_http(url: object) -> None:
    assert _has(validate(_doc(_section(sources=[{"title": "t", "url": url}]))), "url")


def test_lines_schema_source_url_http_ok() -> None:
    assert validate(_doc(_section(sources=[{"title": "t", "url": "http://example.org/a"}]))) == []


def test_lines_schema_source_title_required() -> None:
    assert _has(validate(_doc(_section(sources=[{"title": " ", "url": "https://e.org"}]))), "title")


@pytest.mark.parametrize("value", ["2026-11", "2026-11-28", "2024-02-29"])
def test_lines_schema_as_of_ok(value: str) -> None:
    assert validate(_doc(_section(as_of=value))) == []


@pytest.mark.parametrize("value", ["2026", "2026-13", "2026-02-30", "2026/11/28", "", None])
def test_lines_schema_as_of_bad(value: object) -> None:
    assert _has(validate(_doc(_section(as_of=value))), "as_of")


def test_lines_schema_as_of_required() -> None:
    section = _section()
    del section["as_of"]
    assert _has(validate(_doc(section)), "as_of")


def test_lines_schema_tier_must_not_be_stored() -> None:
    assert _has(validate(_doc(_section(tier=1))), "tier")
    doc = _doc()
    doc["lines"][0]["tier"] = 1
    assert _has(validate(doc), "tier")


@pytest.mark.parametrize("sid", ["가상-1", "Line-A-1", "line a", "line_a", "-a", "a-", "a--b", ""])
def test_lines_schema_section_id_must_be_ascii_slug(sid: str) -> None:
    assert _has(validate(_doc(_section(id=sid))), "id")


def test_lines_schema_section_id_unique_across_lines() -> None:
    doc = _doc()
    other = copy.deepcopy(doc["lines"][0])
    other["id"] = "line-b"
    doc["lines"].append(other)
    assert _has(validate(doc), "겹친다")


def test_lines_schema_line_id_unique_and_slug() -> None:
    doc = _doc()
    other = copy.deepcopy(doc["lines"][0])
    other["sections"][0]["id"] = "line-a-2"
    doc["lines"].append(other)
    assert _has(validate(doc), "겹친다")
    assert _has(validate({"lines": [{**_doc()["lines"][0], "id": "가상선"}]}), "id")


def test_lines_schema_line_needs_sections_and_videos() -> None:
    doc = _doc()
    doc["lines"][0]["sections"] = []
    assert _has(validate(doc), "sections")
    doc = _doc()
    del doc["lines"][0]["videos"]
    assert _has(validate(doc), "videos")


def test_lines_schema_video_fields() -> None:
    doc = _doc()
    doc["lines"][0]["videos"] = [
        {"title": "t", "channel": "c", "url": "https://youtu.be/x", "published": "2026-11-01"}
    ]
    assert validate(doc) == []
    doc["lines"][0]["videos"] = [{"title": "t", "url": "nope"}]
    errors = validate(doc)
    assert _has(errors, "channel")
    assert _has(errors, "url")


def test_lines_schema_kind_must_be_known() -> None:
    assert _has(validate(_doc(_section(kind="모노레일"))), "kind")


def test_lines_schema_from_to_required() -> None:
    section = _section(to="")
    section["from"] = " "
    errors = validate(_doc(section))
    assert _has(errors, "from")
    assert _has(errors, "to")


def test_lines_schema_geometry_kind_rules() -> None:
    assert validate(_doc(_section(geometry_kind="osm", osm_name="가상선"))) == []
    assert validate(_doc(_section(geometry_kind="approx"))) == []
    assert _has(validate(_doc(_section(geometry_kind="osm"))), "osm_name")
    assert _has(validate(_doc(_section(geometry_kind="none", osm_name="가상선"))), "osm_name")
    assert _has(validate(_doc(_section(geometry_kind="guess"))), "geometry_kind")
    assert _has(validate(_doc(_section(geometry_kind="approx", osm_name="가상선"))), "osm_name")


def test_lines_schema_unknown_key_rejected() -> None:
    assert _has(validate(_doc(_section(progress=50))), "progress")


def test_lines_schema_progress_text_rejected() -> None:
    source = {"title": "공정률 57.05% 게시", "url": "https://example.org/a"}
    assert _has(validate(_doc(_section(sources=[source]))), "공정률")


def test_lines_schema_collects_all_errors_with_location() -> None:
    errors = validate(_doc(_section(stage=9, as_of="x")))
    assert len(errors) == 2
    assert all("line-a-1" in e for e in errors)


@pytest.mark.parametrize("doc", [[], {}, {"lines": {}}, {"lines": ["x"]}, {"lines": []}])
def test_lines_schema_bad_top_level(doc: object) -> None:
    assert validate(doc) != []


def test_lines_schema_validate_osm_names() -> None:
    doc = _doc(_section(geometry_kind="osm", osm_name="가상선"))
    assert validate_osm_names(doc, {"가상선"}) == []
    assert _has(validate_osm_names(doc, {"다른선"}), "가상선")


def _write(path: Path, obj: object) -> Path:
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    return path


def test_lines_schema_main_ok(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = _write(tmp_path / "lines.json", _doc(_section(), _section(id="line-a-2", stage=2)))
    assert main([str(path)]) == 0
    out = capsys.readouterr().out
    assert "노선 1개" in out
    assert "구간 2개" in out


def test_lines_schema_main_fails_on_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _write(tmp_path / "lines.json", _doc(_section(sources=[])))
    assert main([str(path)]) == 1
    assert "sources" in capsys.readouterr().err


def test_lines_schema_main_bad_json_and_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    assert main([str(bad)]) == 1
    assert main([str(tmp_path / "none.json")]) == 1
    assert capsys.readouterr().err != ""


def test_lines_schema_main_osm_check(tmp_path: Path) -> None:
    path = _write(tmp_path / "lines.json", _doc(_section(geometry_kind="osm", osm_name="가상선")))

    def collection(name: str) -> dict[str, Any]:
        feature = {"type": "Feature", "properties": {"name": name}, "geometry": None}
        return {"type": "FeatureCollection", "features": [feature]}

    osm = _write(tmp_path / "osm.geojson", collection("다른선"))
    assert main([str(path), "--osm", str(osm)]) == 1
    _write(osm, collection("가상선"))
    assert main([str(path), "--osm", str(osm)]) == 0


def test_lines_schema_kinds_constant() -> None:
    assert set(lines_schema.KINDS) == {"GTX", "광역철도", "일반철도", "도시철도", "경전철", "트램"}


def test_lines_schema_percent_encoded_url_is_not_progress() -> None:
    source = {"title": "가상 고시", "url": "https://example.org/a?q=%ED%8A%B8%EB%9E%A82%20b"}
    assert validate(_doc(_section(sources=[source]))) == []


# ---------------------------------------------------------------- osm-line·nearby_stations


def test_lines_schema_geometry_kinds_constant() -> None:
    assert lines_schema.GEOMETRY_KINDS == (
        "osm",
        "osm-partial",
        "osm-line",
        "approx",
        "point",
        "none",
    )


def test_lines_schema_osm_line_needs_osm_name() -> None:
    assert validate(_doc(_section(geometry_kind="osm-line", osm_name="가상선"))) == []
    assert _has(validate(_doc(_section(geometry_kind="osm-line"))), "osm_name")
    doc = _doc(_section(geometry_kind="osm-line", osm_name="가상선"))
    assert _has(validate_osm_names(doc, {"다른선"}), "가상선")


def test_lines_schema_nearby_stations_shape() -> None:
    ok = [{"station": "나루", "lines": ["기존1호선"]}]
    assert (
        validate(_doc(_section(geometry_kind="osm", osm_name="가상선", nearby_stations=ok))) == []
    )
    assert validate(_doc(_section(nearby_stations=[]))) == []
    for bad in (
        "나루",
        ["나루"],
        [{"station": "나루"}],
        [{"station": "", "lines": ["기존1호선"]}],
        [{"station": "나루", "lines": []}],
        [{"station": "나루", "lines": [1]}],
        [{"station": "나루", "lines": ["기존1호선"], "distance_m": 3}],
    ):
        section = _section(geometry_kind="osm", osm_name="가상선", nearby_stations=bad)
        assert _has(validate(_doc(section)), "nearby_stations"), bad


def test_lines_schema_nearby_stations_only_with_own_geometry() -> None:
    # 구간 선형이 없으면(none·osm-line) 가까운 역을 적을 수 없다
    near = [{"station": "나루", "lines": ["기존1호선"]}]
    assert _has(validate(_doc(_section(nearby_stations=near))), "nearby_stations")
    shared = _section(geometry_kind="osm-line", osm_name="가상선", nearby_stations=near)
    assert _has(validate(_doc(shared)), "nearby_stations")


def _feature(coords: object = None, **props: object) -> dict[str, Any]:
    return {
        "type": "Feature",
        "properties": dict(props),
        "geometry": {
            "type": "MultiLineString",
            "coordinates": [[[131.0, 37.0], [131.01, 37.0]]] if coords is None else coords,
        },
    }


def _fc(*features: dict[str, Any]) -> dict[str, Any]:
    return {"type": "FeatureCollection", "features": list(features)}


def test_lines_schema_section_features_match() -> None:
    doc = _doc(
        _section(id="line-a-1", geometry_kind="osm", osm_name="가상선"),
        _section(id="line-a-2", geometry_kind="osm-line", osm_name="가상선"),
        _section(id="line-a-3", geometry_kind="osm-line", osm_name="가상선"),
        _section(id="line-a-4"),
    )
    fc = _fc(
        _feature(line_id="line-a", section_id="line-a-1", geometry_kind="osm"),
        _feature(
            line_id="line-a",
            section_id=None,
            section_ids=["line-a-2", "line-a-3"],
            geometry_kind="osm-line",
        ),
    )
    assert validate_section_features(doc, fc) == []


def test_lines_schema_section_features_missing_feature() -> None:
    doc = _doc(_section(geometry_kind="osm", osm_name="가상선"))
    assert _has(validate_section_features(doc, _fc()), "line-a-1")
    shared = _doc(_section(geometry_kind="osm-line", osm_name="가상선"))
    assert _has(validate_section_features(shared, _fc()), "line-a-1")


def test_lines_schema_section_features_none_must_have_no_feature() -> None:
    fc = _fc(_feature(line_id="line-a", section_id="line-a-1", geometry_kind="osm"))
    assert _has(validate_section_features(_doc(), fc), "line-a-1")
    shared = _fc(
        _feature(
            line_id="line-a", section_id=None, section_ids=["line-a-1"], geometry_kind="osm-line"
        )
    )
    assert _has(validate_section_features(_doc(), shared), "line-a-1")


def test_lines_schema_section_features_kind_and_line_must_match() -> None:
    doc = _doc(_section(geometry_kind="osm", osm_name="가상선"))
    wrong_kind = _fc(_feature(line_id="line-a", section_id="line-a-1", geometry_kind="approx"))
    assert _has(validate_section_features(doc, wrong_kind), "geometry_kind")
    wrong_line = _fc(_feature(line_id="line-b", section_id="line-a-1", geometry_kind="osm"))
    assert _has(validate_section_features(doc, wrong_line), "line_id")
    # osm 구간을 노선 공유 feature 로 낼 수 없다
    shared = _fc(
        _feature(
            line_id="line-a", section_id=None, section_ids=["line-a-1"], geometry_kind="osm-line"
        )
    )
    assert validate_section_features(doc, shared) != []


def test_lines_schema_section_features_unknown_duplicate_empty() -> None:
    doc = _doc(_section(geometry_kind="osm", osm_name="가상선"))
    good = _feature(line_id="line-a", section_id="line-a-1", geometry_kind="osm")
    assert _has(validate_section_features(doc, _fc(good, good)), "두 번")
    ghost = _feature(line_id="line-a", section_id="line-z-9", geometry_kind="osm")
    assert _has(validate_section_features(doc, _fc(good, ghost)), "line-z-9")
    empty = _feature([], line_id="line-a", section_id="line-a-1", geometry_kind="osm")
    assert _has(validate_section_features(doc, _fc(empty)), "좌표")
    assert validate_section_features(doc, {"type": "FeatureCollection"}) != []


def test_lines_schema_main_sections_check(tmp_path: Path) -> None:
    path = _write(tmp_path / "lines.json", _doc(_section(geometry_kind="osm", osm_name="가상선")))
    sections = _write(tmp_path / "sections.geojson", _fc())
    assert main([str(path), "--sections", str(sections)]) == 1
    _write(sections, _fc(_feature(line_id="line-a", section_id="line-a-1", geometry_kind="osm")))
    assert main([str(path), "--sections", str(sections)]) == 0


# ---------------------------------------------------------------- osm-partial·point


def _point_feature(coords: object = None, **props: object) -> dict[str, Any]:
    return {
        "type": "Feature",
        "properties": dict(props),
        "geometry": {"type": "Point", "coordinates": [131.0, 37.0] if coords is None else coords},
    }


def test_lines_schema_osm_partial_rules() -> None:
    near = [{"station": "나루", "lines": ["기존1호선"]}]
    ok = _section(geometry_kind="osm-partial", osm_name="가상선", nearby_stations=near)
    assert validate(_doc(ok)) == []
    assert _has(validate(_doc(_section(geometry_kind="osm-partial"))), "osm_name")
    assert _has(validate_osm_names(_doc(ok), {"다른선"}), "가상선")


def test_lines_schema_point_rules() -> None:
    # 역 하나짜리 구간 — 시점과 종점이 같고, OSM 선 이름·가까운 역은 적지 않는다
    ok = _section(geometry_kind="point", to="가람")
    assert validate(_doc(ok)) == []
    assert _has(validate(_doc(_section(geometry_kind="point"))), "point")
    with_osm = _section(geometry_kind="point", to="가람", osm_name="x")
    assert _has(validate(_doc(with_osm)), "osm_name")
    near = [{"station": "나루", "lines": ["기존1호선"]}]
    with_near = _section(geometry_kind="point", to="가람", nearby_stations=near)
    assert _has(validate(_doc(with_near)), "nearby_stations")


def test_lines_schema_section_features_partial_and_point_match() -> None:
    doc = _doc(
        _section(id="line-a-1", geometry_kind="osm-partial", osm_name="가상선"),
        _section(id="line-a-2", geometry_kind="point", to="가람"),
    )
    fc = _fc(
        _feature(line_id="line-a", section_id="line-a-1", geometry_kind="osm-partial"),
        _point_feature(line_id="line-a", section_id="line-a-2", geometry_kind="point"),
    )
    assert validate_section_features(doc, fc) == []
    assert _has(validate_section_features(doc, _fc(fc["features"][0])), "line-a-2")
    assert _has(validate_section_features(doc, _fc(fc["features"][1])), "line-a-1")


def test_lines_schema_section_features_geometry_type_follows_kind() -> None:
    doc = _doc(
        _section(id="line-a-1", geometry_kind="osm", osm_name="가상선"),
        _section(id="line-a-2", geometry_kind="point", to="가람"),
    )
    line = _feature(line_id="line-a", section_id="line-a-1", geometry_kind="osm")
    point = _point_feature(line_id="line-a", section_id="line-a-2", geometry_kind="point")
    # 점 구간을 선으로, 선 구간을 점으로 낼 수 없다
    point_as_line = _feature(line_id="line-a", section_id="line-a-2", geometry_kind="point")
    assert _has(validate_section_features(doc, _fc(line, point_as_line)), "Point")
    line_as_point = _point_feature(line_id="line-a", section_id="line-a-1", geometry_kind="osm")
    assert _has(validate_section_features(doc, _fc(line_as_point, point)), "MultiLineString")
    for bad in ([131.0], [131.0, "37"], [[131.0, 37.0]], [131.0, 37.0, 5.0], [True, 37.0]):
        broken = _point_feature(bad, line_id="line-a", section_id="line-a-2", geometry_kind="point")
        assert _has(validate_section_features(doc, _fc(line, broken)), "좌표"), bad
    shared = _point_feature(
        line_id="line-a", section_id=None, section_ids=["line-a-2"], geometry_kind="point"
    )
    assert validate_section_features(doc, _fc(line, shared)) != []


def test_lines_schema_plan_status_draft_or_absent() -> None:
    assert lines_schema.validate(_doc(_section(plan_status="draft"))) == []
    assert lines_schema.validate(_doc(_section())) == []
    errors = lines_schema.validate(_doc(_section(plan_status="final")))
    assert _has(errors, "plan_status")


def test_lines_schema_approx_needs_exactly_one_feature() -> None:
    doc = _doc(_section(id="gtx-d-1", geometry_kind="approx", nearby_stations=[]))
    feature = {
        "type": "Feature",
        "properties": {"line_id": "line-a", "section_id": "gtx-d-1", "geometry_kind": "approx"},
        "geometry": {"type": "MultiLineString", "coordinates": [[[131.0, 37.0], [131.1, 37.0]]]},
    }
    one = {"type": "FeatureCollection", "features": [feature]}
    two = {"type": "FeatureCollection", "features": [feature, feature]}
    assert lines_schema.validate_section_features(doc, one) == []
    empty = {"type": "FeatureCollection", "features": []}
    assert lines_schema.validate_section_features(doc, empty) != []
    assert lines_schema.validate_section_features(doc, two) != []


def _draft_approx(**nearby_over: object) -> dict[str, Any]:
    item: dict[str, Any] = {"station": "청라국제도시", "lines": ["공항철도 1호선"]}
    item.update(nearby_over)
    return _section(
        geometry_kind="approx",
        plan_status="draft",
        stage=1,
        target_open=None,
        nearby_stations=[item],
    )


def test_lines_schema_undecided_nearby_ok() -> None:
    doc = _doc(_draft_approx(position="undecided", plan_name="청라"))
    assert validate(doc) == []


def test_lines_schema_undecided_needs_plan_name() -> None:
    assert _has(validate(_doc(_draft_approx(position="undecided"))), "plan_name")


def test_lines_schema_position_only_undecided() -> None:
    assert _has(validate(_doc(_draft_approx(position="fixed", plan_name="청라"))), "position")


def test_lines_schema_plan_name_needs_undecided() -> None:
    assert _has(validate(_doc(_draft_approx(plan_name="청라"))), "position")


def test_lines_schema_undecided_only_in_draft_section() -> None:
    section = _draft_approx(position="undecided", plan_name="청라")
    del section["plan_status"]
    assert _has(validate(_doc(section)), "수립안")
