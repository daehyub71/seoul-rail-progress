"""changes.json(5차 국가철도망 등 계획 변화 묶음)을 검사한다.

    venv/bin/python -m pipeline.changes_schema data/changes.json --lines data/lines.json

검사 항목은 묶음 모양, 날짜, 출처 링크, 구간·노선 id 가 lines.json 과 맞는지,
계획 상태(draft 묶음의 신설 구간은 lines.json 에서도 draft 여야 한다), 공정률 글 금지다.
표준 라이브러리와 pipeline.lines_schema 만 쓴다.
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from pipeline import lines_schema

KINDS: Final[tuple[str, ...]] = ("new", "scope", "rename", "removed", "candidate")
STATUSES: Final[tuple[str, ...]] = ("draft", "final")
_TOP_KEYS: Final[frozenset[str]] = frozenset({"updated", "sets"})
_SET_KEYS: Final[frozenset[str]] = frozenset({"id", "date", "title", "status", "sources", "items"})
_ITEM_KEYS: Final[frozenset[str]] = frozenset(
    {"kind", "line_id", "section_id", "label", "before", "after", "note"}
)
_TEXT_ITEM_KEYS: Final[tuple[str, ...]] = ("label", "before", "after", "note")


def _is_date(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return datetime.date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _is_text(value: object) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _is_http_url(value: object) -> bool:
    return isinstance(value, str) and value.startswith(("http://", "https://"))


def _section_index(lines_doc: object) -> dict[str, tuple[str, dict[str, Any]]]:
    """구간 id → (노선 id, 구간). lines.json 이 모양이 아니면 빈 목록."""
    index: dict[str, tuple[str, dict[str, Any]]] = {}
    if not isinstance(lines_doc, dict):
        return index
    for line in lines_doc.get("lines", []):
        if not isinstance(line, dict):
            continue
        for section in line.get("sections", []):
            if isinstance(section, dict) and isinstance(section.get("id"), str):
                index[section["id"]] = (str(line.get("id")), section)
    return index


def _check_item(
    item: object,
    where: str,
    set_status: object,
    sections: Mapping[str, tuple[str, dict[str, Any]]],
    line_ids: set[str],
) -> list[str]:
    if not isinstance(item, dict):
        return [f"{where}: 항목은 객체여야 한다"]
    errors = [f"{where}: 모르는 키 {k!r}" for k in item if k not in _ITEM_KEYS]
    errors += [f"{where}: 키 {k!r} 가 없다" for k in _ITEM_KEYS if k not in item]
    if item.get("kind") not in KINDS:
        errors.append(f"{where}: kind 는 {'·'.join(KINDS)} 중 하나여야 한다: {item.get('kind')!r}")
    if not _is_text(item.get("label")):
        errors.append(f"{where}: label 이 비어 있다")
    for key in ("before", "after", "note"):
        if item.get(key) is not None and not isinstance(item.get(key), str):
            errors.append(f"{where}: {key} 는 글 또는 null 이어야 한다")
    for key in _TEXT_ITEM_KEYS:
        value = item.get(key)
        if isinstance(value, str) and lines_schema.has_progress_figure(value):
            errors.append(
                f"{where}: {key} 에 공정률 글이 있다(공정률·숫자% 는 싣지 않는다): {value!r}"
            )

    line_id = item.get("line_id")
    section_id = item.get("section_id")
    if section_id is not None:
        if section_id not in sections:
            errors.append(f"{where}: lines.json 에 없는 구간 {section_id!r}")
        else:
            owner, section = sections[section_id]
            if line_id != owner:
                errors.append(
                    f"{where}: 구간 {section_id} 의 노선은 {owner!r} 인데 line_id 는 {line_id!r}"
                )
            new_in_draft = item.get("kind") == "new" and set_status == "draft"
            if new_in_draft and section.get("plan_status") != "draft":
                errors.append(f"{where}: 신설 구간 {section_id} 은 plan_status 가 draft 여야 한다")
    elif line_id is not None and line_id not in line_ids:
        errors.append(f"{where}: lines.json 에 없는 노선 {line_id!r}")
    return errors


def validate(doc: object, lines_doc: object) -> list[str]:
    """changes.json 내용을 검사해 오류 문장 목록을 돌려준다.

    Args:
        doc: json.load 로 읽은 changes.json.
        lines_doc: json.load 로 읽은 lines.json (구간·노선 id 와 plan_status 를 본다).

    Returns:
        오류 문장 목록. 비어 있으면 통과.
    """
    if not isinstance(doc, dict):
        return ["changes.json: 최상위가 객체여야 한다"]
    errors = [f"changes.json: 모르는 키 {k!r}" for k in doc if k not in _TOP_KEYS]
    if not _is_date(doc.get("updated")):
        errors.append(f"changes.json: updated 는 YYYY-MM-DD 여야 한다: {doc.get('updated')!r}")
    sets = doc.get("sets")
    if not isinstance(sets, list):
        return [*errors, "changes.json: sets 는 배열이어야 한다"]

    sections = _section_index(lines_doc)
    line_ids = {owner for owner, _ in sections.values()}
    if isinstance(lines_doc, dict):
        line_ids |= {
            str(line.get("id")) for line in lines_doc.get("lines", []) if isinstance(line, dict)
        }
    seen_ids: set[object] = set()
    for i, doc_set in enumerate(sets):
        where = f"sets[{i}]"
        if not isinstance(doc_set, dict):
            errors.append(f"{where}: 묶음은 객체여야 한다")
            continue
        label = doc_set.get("id")
        where = f"묶음 {label!r}"
        errors += [f"{where}: 모르는 키 {k!r}" for k in doc_set if k not in _SET_KEYS]
        errors += [f"{where}: 키 {k!r} 가 없다" for k in _SET_KEYS if k not in doc_set]
        if not _is_text(label):
            errors.append(f"{where}: id 가 비어 있다")
        elif label in seen_ids:
            errors.append(f"{where}: 묶음 id 가 중복이다")
        seen_ids.add(label)
        if not _is_date(doc_set.get("date")):
            errors.append(f"{where}: date 는 YYYY-MM-DD 여야 한다: {doc_set.get('date')!r}")
        if not _is_text(doc_set.get("title")):
            errors.append(f"{where}: title 이 비어 있다")
        if doc_set.get("status") not in STATUSES:
            errors.append(
                f"{where}: status 는 draft 또는 final 이어야 한다: {doc_set.get('status')!r}"
            )
        sources = doc_set.get("sources")
        if not isinstance(sources, list) or not sources:
            errors.append(f"{where}: 출처가 하나 이상 있어야 한다")
        else:
            for j, source in enumerate(sources):
                if not isinstance(source, dict) or not _is_text(source.get("title")):
                    errors.append(f"{where}: 출처[{j}] 의 title 이 비어 있다")
                elif not _is_http_url(source.get("url")):
                    errors.append(f"{where}: 출처[{j}] 의 url 은 http(s) 여야 한다")
        items = doc_set.get("items")
        if not isinstance(items, list):
            errors.append(f"{where}: items 는 배열이어야 한다")
            continue
        for j, item in enumerate(items):
            errors += _check_item(
                item, f"{where} 항목[{j}]", doc_set.get("status"), sections, line_ids
            )
    return errors


def _item_count(doc: Mapping[str, Any]) -> int:
    return sum(len(s.get("items", [])) for s in doc.get("sets", []) if isinstance(s, dict))


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="pipeline.changes_schema", description="changes.json 을 검사한다."
    )
    parser.add_argument("path", type=Path, help="검사할 changes.json")
    parser.add_argument(
        "--lines", type=Path, default=Path("data/lines.json"), help="lines.json 경로"
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """명령줄 진입점.

    Args:
        argv: 인자 목록. None 이면 sys.argv.

    Returns:
        0 은 통과, 1 은 오류가 있거나 파일을 읽지 못했을 때.
    """
    args = _parse_args(argv)
    try:
        with args.path.open(encoding="utf-8") as f:
            doc = json.load(f)
        with args.lines.open(encoding="utf-8") as f:
            lines_doc = json.load(f)
    except (OSError, ValueError) as exc:
        print(f"실패: {exc}")
        return 1
    errors = validate(doc, lines_doc)
    if errors:
        for message in errors:
            print(message)
        print(f"실패: 오류 {len(errors)}개")
        return 1
    count = len(doc.get("sets", []))
    print(f"OK 묶음 {count} · 항목 {_item_count(doc)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
