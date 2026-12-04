"""changes.json 검사 테스트 — 묶음 모양·출처·구간 연결·계획 상태·공정률 금지를 고정한다."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from pipeline import changes_schema

REPO = Path(__file__).resolve().parent.parent

LINES: dict[str, Any] = {
    "as_of": "2026-11-28",
    "lines": [
        {
            "id": "line-a",
            "name": "가상선",
            "videos": [],
            "sections": [
                {"id": "line-a-1", "plan_status": "draft"},
                {"id": "line-a-2"},
            ],
        },
        {"id": "line-b", "name": "나선", "videos": [], "sections": [{"id": "line-b-1"}]},
    ],
}


def _item(**over: object) -> dict[str, Any]:
    base: dict[str, Any] = {
        "kind": "new",
        "line_id": "line-a",
        "section_id": "line-a-1",
        "label": "가상 구간",
        "before": None,
        "after": "1단계",
        "note": None,
    }
    base.update(over)
    return base


def _doc(items: list[dict[str, Any]] | None = None, **over: object) -> dict[str, Any]:
    doc_set: dict[str, Any] = {
        "id": "set-1",
        "date": "2026-12-04",
        "title": "가상 묶음",
        "status": "draft",
        "sources": [{"title": "가상 고시", "url": "https://example.org/a"}],
        "items": items if items is not None else [_item()],
    }
    doc_set.update(over)
    return {"updated": "2026-12-04", "sets": [doc_set]}


def _has(errors: list[str], needle: str) -> bool:
    return any(needle in e for e in errors)


def test_changes_schema_valid_doc_has_no_errors() -> None:
    assert changes_schema.validate(_doc(), LINES) == []


def test_changes_schema_real_data_passes() -> None:
    changes = json.loads((REPO / "data" / "changes.json").read_text(encoding="utf-8"))
    lines = json.loads((REPO / "data" / "lines.json").read_text(encoding="utf-8"))
    assert changes_schema.validate(changes, lines) == []


@pytest.mark.parametrize("value", ["2026-2-1", "2026/12/04", "", None])
def test_changes_schema_updated_must_be_date(value: object) -> None:
    doc = _doc()
    doc["updated"] = value
    assert changes_schema.validate(doc, LINES) != []


def test_changes_schema_set_date_must_be_date() -> None:
    assert _has(changes_schema.validate(_doc(date="2026-13-01"), LINES), "date")


def test_changes_schema_status_draft_or_final_only() -> None:
    assert changes_schema.validate(_doc(status="final"), LINES) == []
    assert _has(changes_schema.validate(_doc(status="maybe"), LINES), "status")


def test_changes_schema_kind_must_be_known() -> None:
    assert _has(changes_schema.validate(_doc([_item(kind="moved")]), LINES), "kind")


def test_changes_schema_all_five_kinds_accepted() -> None:
    items = [
        _item(kind=k, label=f"{k} 항목") for k in ("new", "scope", "rename", "removed", "candidate")
    ]
    assert changes_schema.validate(_doc(items), LINES) == []


def test_changes_schema_label_must_not_be_empty() -> None:
    assert _has(changes_schema.validate(_doc([_item(label="  ")]), LINES), "label")


def test_changes_schema_sources_need_one_http_url() -> None:
    assert _has(changes_schema.validate(_doc(sources=[]), LINES), "출처")
    bad = _doc(sources=[{"title": "x", "url": "ftp://example.org/a"}])
    assert _has(changes_schema.validate(bad, LINES), "url")


def test_changes_schema_set_id_must_be_unique() -> None:
    doc = _doc()
    doc["sets"].append(copy.deepcopy(doc["sets"][0]))
    assert _has(changes_schema.validate(doc, LINES), "중복")


def test_changes_schema_section_must_exist() -> None:
    errors = changes_schema.validate(_doc([_item(section_id="nope-1")]), LINES)
    assert _has(errors, "nope-1")


def test_changes_schema_line_must_match_section_line() -> None:
    errors = changes_schema.validate(_doc([_item(line_id="line-b")]), LINES)
    assert _has(errors, "line-a-1")


def test_changes_schema_section_null_needs_known_line_or_null() -> None:
    assert changes_schema.validate(_doc([_item(section_id=None, line_id=None)]), LINES) == []
    assert changes_schema.validate(_doc([_item(section_id=None, line_id="line-b")]), LINES) == []
    assert _has(
        changes_schema.validate(_doc([_item(section_id=None, line_id="zzz")]), LINES), "zzz"
    )


def test_changes_schema_new_section_must_be_draft_when_set_is_draft() -> None:
    errors = changes_schema.validate(_doc([_item(section_id="line-a-2", line_id="line-a")]), LINES)
    assert _has(errors, "draft")


def test_changes_schema_new_section_final_set_is_not_checked_for_draft() -> None:
    doc = _doc([_item(section_id="line-a-2", line_id="line-a")], status="final")
    assert changes_schema.validate(doc, LINES) == []


@pytest.mark.parametrize("text", ["공정률 40%", "진행 45 %", "공정률 없음"])
def test_changes_schema_progress_text_rejected(text: str) -> None:
    errors = changes_schema.validate(_doc([_item(note=text)]), LINES)
    assert _has(errors, "공정률")


def test_changes_schema_progress_text_in_before_after_rejected() -> None:
    assert _has(changes_schema.validate(_doc([_item(after="70%")]), LINES), "공정률")
    assert _has(changes_schema.validate(_doc([_item(before="공정률 10")]), LINES), "공정률")


def test_changes_schema_unknown_item_key_rejected() -> None:
    item = _item()
    item["extra"] = 1
    assert _has(changes_schema.validate(_doc([item]), LINES), "extra")


def test_changes_schema_cli_ok_and_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lines_path = tmp_path / "lines.json"
    lines_path.write_text(json.dumps(LINES, ensure_ascii=False), encoding="utf-8")
    good = tmp_path / "good.json"
    good.write_text(json.dumps(_doc(), ensure_ascii=False), encoding="utf-8")
    assert changes_schema.main([str(good), "--lines", str(lines_path)]) == 0
    assert "OK 묶음 1 · 항목 1" in capsys.readouterr().out
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(_doc(status="x"), ensure_ascii=False), encoding="utf-8")
    assert changes_schema.main([str(bad), "--lines", str(lines_path)]) == 1
    assert "status" in capsys.readouterr().out
