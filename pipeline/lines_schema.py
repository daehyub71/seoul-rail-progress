"""data/lines.json 검증기 — 노선 → 구간(sections) 구조 (SPEC §5, N2).

기본 단위는 구간이다. 구간마다 단계(1~7)·개통 목표·출처·기준일이 있어야 한다.
등급은 파일에 적지 않고 tier_of(stage) 로 계산한다.

실행:
    python -m pipeline.lines_schema data/lines.json [--osm public/data/new_osm.geojson]
        [--sections public/data/sections.geojson]

오류가 하나라도 있으면 종료 코드 1 이다. 네트워크·시계를 쓰지 않는다.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from collections.abc import Collection, Sequence
from datetime import date
from pathlib import Path
from typing import Any, Final
from urllib.parse import urlsplit

# 노선 종류 (수집 지시서 research/prompt-lines-sections.txt 의 6종)
KINDS: Final[tuple[str, ...]] = ("GTX", "광역철도", "일반철도", "도시철도", "경전철", "트램")
# 선형: OSM 구간 선형 / OSM 선이 구간의 일부만 덮어 덮은 만큼만 그린 것 /
# OSM 노선 전체 선형만 있고 구간으로 자르지 못함 / 경유 좌표를 이은 개략 선형 /
# 역 하나짜리 구간의 역 좌표 한 점 / 선형 없음 (SPEC §5)
GEOMETRY_KINDS: Final[tuple[str, ...]] = (
    "osm",
    "osm-partial",
    "osm-line",
    "approx",
    "point",
    "none",
)
# osm_name 을 적는 종류
_OSM_KINDS: Final[frozenset[str]] = frozenset({"osm", "osm-partial", "osm-line"})
# 구간 자신의 feature 하나를 갖는 종류
_OWN_FEATURE_KINDS: Final[frozenset[str]] = frozenset({"osm", "osm-partial", "approx", "point"})
# 가까운 운영 역(nearby_stations)을 적는 종류 — 구간 선형이 있는 종류만
_NEARBY_KINDS: Final[frozenset[str]] = frozenset({"osm", "osm-partial", "approx"})
# 점(Point) feature 로 내보내는 종류 — 나머지는 MultiLineString
_POINT_KIND: Final[str] = "point"
_SHARED_KIND: Final[str] = "osm-line"

MIN_STAGE: Final[int] = 1
MAX_STAGE: Final[int] = 7

_TIER_LABELS: Final[dict[int | None, str]] = {
    1: "공사 중",
    2: "확정 계획",
    3: "구상",
    None: "개통",
}

_SLUG_RE: Final[re.Pattern[str]] = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_TARGET_OPEN_RE: Final[re.Pattern[str]] = re.compile(r"\d{4}(?:-(?:0[1-9]|1[0-2]))?")
_AS_OF_MONTH_RE: Final[re.Pattern[str]] = re.compile(r"\d{4}-(?:0[1-9]|1[0-2])")
_AS_OF_DAY_RE: Final[re.Pattern[str]] = re.compile(r"\d{4}-\d{2}-\d{2}")
# 공정률 숫자는 싣지 않는다 (프로젝트 CLAUDE.md 데이터 원칙)
_PROGRESS_RE: Final[re.Pattern[str]] = re.compile(r"공정률|\d\s*[%％]")


def has_progress_figure(text: str) -> bool:
    """글에 공정률 문구나 "숫자%" 가 들어 있는지 본다.

    Args:
        text: 살펴볼 글.

    Returns:
        들어 있으면 True.
    """
    return _PROGRESS_RE.search(text) is not None


_TOP_KEYS: Final[frozenset[str]] = frozenset({"as_of", "note", "lines"})
_LINE_KEYS: Final[frozenset[str]] = frozenset({"id", "name", "videos", "sections"})
_SECTION_KEYS: Final[frozenset[str]] = frozenset(
    {
        "id",
        "from",
        "to",
        "kind",
        "stage",
        "target_open",
        "sources",
        "as_of",
        "geometry_kind",
        "osm_name",
        "transfers",
        "nearby_stations",
        "research_row",
        "plan_status",
    }
)
# 계획 상태: 5차 국가철도망 수립안 등 아직 고시되지 않은 계획은 draft 로만 적는다
_PLAN_STATUSES: Final[tuple[str, ...]] = ("draft",)
_SOURCE_KEYS: Final[frozenset[str]] = frozenset({"title", "url"})
_VIDEO_KEYS: Final[frozenset[str]] = frozenset({"title", "channel", "url", "published"})
# position="undecided" + plan_name: 수립안 노선도에 이름만 있고
# 역 위치가 정해지지 않은 경유지(청라 등)
_NEARBY_KEYS: Final[frozenset[str]] = frozenset({"station", "lines", "position", "plan_name"})


def tier_of(stage: int) -> int | None:
    """단계에서 등급을 계산한다 (SPEC §1.1).

    Args:
        stage: 단계 1~7.

    Returns:
        1·2단계는 3(구상), 3·4단계는 2(확정 계획), 5·6단계는 1(공사 중),
        7단계(개통)는 등급이 없으므로 None.

    Raises:
        ValueError: stage 가 1~7 의 정수가 아닐 때.
    """
    if isinstance(stage, bool) or not isinstance(stage, int):
        raise ValueError(f"stage 는 정수여야 한다: {stage!r}")
    if not MIN_STAGE <= stage <= MAX_STAGE:
        raise ValueError(f"stage 는 {MIN_STAGE}~{MAX_STAGE} 여야 한다: {stage}")
    if stage <= 2:
        return 3
    if stage <= 4:
        return 2
    if stage <= 6:
        return 1
    return None


def tier_label(stage: int) -> str:
    """단계에 해당하는 등급 이름을 돌려준다.

    Args:
        stage: 단계 1~7.

    Returns:
        "구상"·"확정 계획"·"공사 중"·"개통" 가운데 하나.

    Raises:
        ValueError: stage 가 1~7 의 정수가 아닐 때.
    """
    return _TIER_LABELS[tier_of(stage)]


def _is_text(value: object) -> bool:
    """비어 있지 않은 문자열인지 본다."""
    return isinstance(value, str) and value.strip() != ""


def _is_http_url(value: object) -> bool:
    """http/https 이고 호스트가 있는 URL 인지 본다."""
    if not isinstance(value, str) or value != value.strip():
        return False
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and parts.netloc != ""


def _is_slug(value: object) -> bool:
    """ASCII 슬러그(소문자·숫자·하이픈)인지 본다."""
    return isinstance(value, str) and _SLUG_RE.fullmatch(value) is not None


def _is_as_of(value: object) -> bool:
    """기준일 형식(YYYY-MM 또는 실제 날짜 YYYY-MM-DD)인지 본다."""
    if not isinstance(value, str):
        return False
    if _AS_OF_MONTH_RE.fullmatch(value):
        return True
    if _AS_OF_DAY_RE.fullmatch(value):
        try:
            date.fromisoformat(value)
        except ValueError:
            return False
        return True
    return False


def _strings(value: object) -> list[str]:
    """값 안의 모든 문자열을 순서대로 모은다 (url 값은 뺀다 — 퍼센트 인코딩이 들어 있다)."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for k, v in value.items() if k != "url" for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def _check_keys(obj: dict[str, Any], allowed: frozenset[str], where: str) -> list[str]:
    """허용하지 않는 키를 찾는다. tier 는 따로 알린다."""
    errors: list[str] = []
    for key in obj:
        if key == "tier":
            errors.append(f"{where}: tier 는 저장하지 않는다 — stage 에서 계산한다")
        elif key not in allowed:
            errors.append(f"{where}: 모르는 키 {key!r}")
    return errors


def _check_sources(sources: object, where: str) -> list[str]:
    """출처 목록을 검사한다 — 1개 이상, 제목과 http/https url."""
    if not isinstance(sources, list) or not sources:
        return [f"{where}: sources 가 1개 이상 있어야 한다"]
    errors: list[str] = []
    for i, source in enumerate(sources):
        at = f"{where} sources[{i}]"
        if not isinstance(source, dict):
            errors.append(f"{at}: sources 항목은 객체여야 한다")
            continue
        errors += _check_keys(source, _SOURCE_KEYS, at)
        if not _is_text(source.get("title")):
            errors.append(f"{at}: title 이 비어 있다")
        if not _is_http_url(source.get("url")):
            errors.append(f"{at}: url 은 http/https 여야 한다: {source.get('url')!r}")
    return errors


def _check_videos(videos: object, where: str) -> list[str]:
    """영상 목록을 검사한다 — 빈 배열은 허용한다."""
    if not isinstance(videos, list):
        return [f"{where}: videos 는 배열이어야 한다(없으면 빈 배열)"]
    errors: list[str] = []
    for i, video in enumerate(videos):
        at = f"{where} videos[{i}]"
        if not isinstance(video, dict):
            errors.append(f"{at}: videos 항목은 객체여야 한다")
            continue
        errors += _check_keys(video, _VIDEO_KEYS, at)
        for key in ("title", "channel", "published"):
            if not _is_text(video.get(key)):
                errors.append(f"{at}: {key} 가 비어 있다")
        if not _is_http_url(video.get("url")):
            errors.append(f"{at}: url 은 http/https 여야 한다: {video.get('url')!r}")
    return errors


def _check_nearby_stations(section: dict[str, Any], where: str) -> list[str]:
    """nearby_stations 를 검사한다 — 구간 선형 가까이에 있는 운영 역 후보(확정 환승역 아님)."""
    nearby = section["nearby_stations"]
    if not isinstance(nearby, list):
        return [f"{where}: nearby_stations 는 배열이어야 한다"]
    errors: list[str] = []
    if nearby and section.get("geometry_kind") not in _NEARBY_KINDS:
        errors.append(
            f"{where}: nearby_stations 는 구간 선형이 있을 때(osm·osm-partial·approx)만 채운다"
        )
    for i, item in enumerate(nearby):
        at = f"{where} nearby_stations[{i}]"
        if not isinstance(item, dict):
            errors.append(f"{at}: nearby_stations 항목은 객체여야 한다")
            continue
        errors += [
            f"{at}: nearby_stations 에 모르는 키 {k!r}" for k in item if k not in _NEARBY_KEYS
        ]
        if not _is_text(item.get("station")):
            errors.append(f"{at}: nearby_stations 의 station 이 비어 있다")
        lines = item.get("lines")
        if not isinstance(lines, list) or not lines or not all(_is_text(x) for x in lines):
            errors.append(f"{at}: nearby_stations 의 lines 는 노선 이름 1개 이상이어야 한다")
        if "position" in item or "plan_name" in item:
            if item.get("position") != "undecided":
                errors.append(f"{at}: position 은 \"undecided\" 만 쓴다")
            if not _is_text(item.get("plan_name")):
                errors.append(f"{at}: 위치 미정 경유지는 plan_name(노선도 이름)이 있어야 한다")
            if section.get("plan_status") != "draft":
                errors.append(f"{at}: 위치 미정 경유지는 수립안 구간(plan_status=draft)에만 둔다")
    return errors


def _check_section(section: dict[str, Any], where: str) -> list[str]:
    """구간 하나를 검사한다 (id 는 호출하는 쪽에서 본다)."""
    errors = _check_keys(section, _SECTION_KEYS, where)
    for key in ("from", "to"):
        if not _is_text(section.get(key)):
            errors.append(f"{where}: {key} 가 비어 있다")
    if section.get("kind") not in KINDS:
        errors.append(
            f"{where}: kind 는 {'·'.join(KINDS)} 중 하나여야 한다: {section.get('kind')!r}"
        )

    stage = section.get("stage")
    if isinstance(stage, bool) or not isinstance(stage, int) or not MIN_STAGE <= stage <= MAX_STAGE:
        errors.append(f"{where}: stage 는 {MIN_STAGE}~{MAX_STAGE} 의 정수여야 한다: {stage!r}")

    if "target_open" not in section:
        errors.append(f"{where}: target_open 이 없다(미정이면 null)")
    else:
        target = section["target_open"]
        ok = target is None or (
            isinstance(target, str) and _TARGET_OPEN_RE.fullmatch(target) is not None
        )
        if not ok:
            errors.append(f"{where}: target_open 은 YYYY·YYYY-MM·null 이어야 한다: {target!r}")

    errors += _check_sources(section.get("sources"), where)

    if not _is_as_of(section.get("as_of")):
        errors.append(
            f"{where}: as_of 는 YYYY-MM 또는 YYYY-MM-DD 여야 한다: {section.get('as_of')!r}"
        )

    geometry_kind = section.get("geometry_kind")
    if geometry_kind not in GEOMETRY_KINDS:
        errors.append(
            f"{where}: geometry_kind 는 {'·'.join(GEOMETRY_KINDS)} 중 하나여야 한다: "
            f"{geometry_kind!r}"
        )
    elif geometry_kind in _OSM_KINDS:
        if not _is_text(section.get("osm_name")):
            errors.append(f"{where}: geometry_kind 가 {geometry_kind} 이면 osm_name 이 있어야 한다")
    elif "osm_name" in section:
        errors.append(
            f"{where}: osm_name 은 geometry_kind 가 osm·osm-partial·osm-line 일 때만 적는다"
        )
    if geometry_kind == _POINT_KIND and section.get("from") != section.get("to"):
        errors.append(f"{where}: geometry_kind 가 point 이면 from 과 to 가 같은 역이어야 한다")

    if "transfers" in section and not isinstance(section["transfers"], list):
        errors.append(f"{where}: transfers 는 배열이어야 한다")
    if "nearby_stations" in section:
        errors += _check_nearby_stations(section, where)
    if "plan_status" in section and section["plan_status"] not in _PLAN_STATUSES:
        errors.append(
            f"{where}: plan_status 는 draft 이거나 없어야 한다: {section['plan_status']!r}"
        )
    if "research_row" in section:
        row = section["research_row"]
        if isinstance(row, bool) or not isinstance(row, int) or row < 0:
            errors.append(f"{where}: research_row 는 0 이상의 정수여야 한다: {row!r}")

    if any(_PROGRESS_RE.search(text) for text in _strings(section)):
        errors.append(f"{where}: 공정률 숫자는 싣지 않는다")
    return errors


def validate(doc: object) -> list[str]:
    """lines.json 내용을 검사해 오류 메시지 목록을 돌려준다.

    첫 오류에서 멈추지 않고 전부 모은다. 메시지 앞에 노선·구간 id 를 붙인다.

    Args:
        doc: json.load 로 읽은 값. 최상위는 `{"lines": [...]}` 객체여야 한다.

    Returns:
        오류 메시지 목록. 비어 있으면 통과.
    """
    if not isinstance(doc, dict):
        return ["최상위는 객체여야 한다"]
    errors = _check_keys(doc, _TOP_KEYS, "최상위")
    if "as_of" in doc and not _is_as_of(doc["as_of"]):
        errors.append(f"최상위: as_of 는 YYYY-MM 또는 YYYY-MM-DD 여야 한다: {doc['as_of']!r}")
    lines = doc.get("lines")
    if not isinstance(lines, list) or not lines:
        errors.append("최상위: lines 가 1개 이상 있어야 한다")
        return errors

    seen_lines: set[str] = set()
    seen_sections: set[str] = set()
    for i, line in enumerate(lines):
        if not isinstance(line, dict):
            errors.append(f"lines[{i}]: 노선은 객체여야 한다")
            continue
        line_id = line.get("id")
        where = f"노선 {line_id}" if isinstance(line_id, str) and line_id else f"lines[{i}]"
        errors += _check_keys(line, _LINE_KEYS, where)
        if not _is_slug(line_id):
            errors.append(f"{where}: id 는 ASCII 슬러그여야 한다: {line_id!r}")
        elif not isinstance(line_id, str) or line_id in seen_lines:
            errors.append(f"{where}: 노선 id 가 겹친다")
        else:
            seen_lines.add(line_id)
        if not _is_text(line.get("name")):
            errors.append(f"{where}: name 이 비어 있다")
        errors += _check_videos(line.get("videos"), where)

        sections = line.get("sections")
        if not isinstance(sections, list) or not sections:
            errors.append(f"{where}: sections 가 1개 이상 있어야 한다")
            continue
        for j, section in enumerate(sections):
            if not isinstance(section, dict):
                errors.append(f"{where} sections[{j}]: 구간은 객체여야 한다")
                continue
            section_id = section.get("id")
            at = (
                f"구간 {section_id}"
                if isinstance(section_id, str) and section_id
                else f"{where} sections[{j}]"
            )
            if not _is_slug(section_id):
                errors.append(f"{at}: id 는 ASCII 슬러그여야 한다: {section_id!r}")
            elif not isinstance(section_id, str) or section_id in seen_sections:
                errors.append(f"{at}: 구간 id 가 겹친다")
            else:
                seen_sections.add(section_id)
            errors += _check_section(section, at)
    return errors


def _sections(doc: object) -> list[dict[str, Any]]:
    """문서에서 구간 객체만 순서대로 모은다 (모양이 틀린 것은 건너뛴다)."""
    if not isinstance(doc, dict) or not isinstance(doc.get("lines"), list):
        return []
    found: list[dict[str, Any]] = []
    for line in doc["lines"]:
        if isinstance(line, dict) and isinstance(line.get("sections"), list):
            found += [s for s in line["sections"] if isinstance(s, dict)]
    return found


def validate_osm_names(doc: object, osm_names: Collection[str]) -> list[str]:
    """geometry_kind 가 osm·osm-line 인 구간의 osm_name 이 OSM 선형 파일에 있는지 본다.

    Args:
        doc: json.load 로 읽은 lines.json.
        osm_names: new_osm.geojson 에 있는 노선 이름들.

    Returns:
        오류 메시지 목록. 비어 있으면 통과.
    """
    errors: list[str] = []
    for section in _sections(doc):
        if section.get("geometry_kind") not in _OSM_KINDS:
            continue
        name = section.get("osm_name")
        if name not in osm_names:
            errors.append(f"구간 {section.get('id')}: osm_name {name!r} 이 OSM 선형 파일에 없다")
    return errors


def _is_point_coords(value: object) -> bool:
    """GeoJSON 점 좌표 [경도, 위도] — 유한한 실수 두 개인지 본다 (bool 은 뺀다)."""
    if not isinstance(value, list) or len(value) != 2:
        return False
    return all(
        isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in value
    )


def _section_lines(doc: object) -> dict[str, str]:
    """구간 id → 노선 id."""
    found: dict[str, str] = {}
    if not isinstance(doc, dict) or not isinstance(doc.get("lines"), list):
        return found
    for line in doc["lines"]:
        if not isinstance(line, dict) or not isinstance(line.get("sections"), list):
            continue
        for section in line["sections"]:
            if isinstance(section, dict) and isinstance(section.get("id"), str):
                found[section["id"]] = str(line.get("id"))
    return found


def validate_section_features(doc: object, geojson: object) -> list[str]:
    """구간과 sections.geojson 의 feature 가 서로 맞는지 본다 (PLAN §4 데이터 계약).

    - geometry_kind 가 osm·approx 인 구간은 section_id 가 그 구간인 feature 가 정확히 하나.
    - osm-line 인 구간은 section_ids 에 그 구간이 든 osm-line feature 가 정확히 하나
      (노선 선형을 여러 구간이 함께 쓴다).
    - none 인 구간은 어느 feature 에도 없다.
    - feature 의 geometry_kind·line_id 는 구간과 같고, lines.json 에 없는 구간을 가리키지 않는다.
    - geometry 종류는 구간에 맞는다: point 는 Point(좌표 두 수),
      나머지는 MultiLineString(비지 않음).

    Args:
        doc: json.load 로 읽은 lines.json.
        geojson: json.load 로 읽은 sections.geojson.

    Returns:
        오류 메시지 목록. 비어 있으면 통과.
    """
    if not isinstance(geojson, dict) or not isinstance(geojson.get("features"), list):
        return ["sections.geojson: features 배열이 없다"]
    kinds = {str(s.get("id")): s.get("geometry_kind") for s in _sections(doc)}
    line_of = _section_lines(doc)
    errors: list[str] = []
    seen: Counter[str] = Counter()
    for i, feature in enumerate(geojson["features"]):
        where = f"sections.geojson features[{i}]"
        properties = feature.get("properties") if isinstance(feature, dict) else None
        if not isinstance(properties, dict):
            errors.append(f"{where}: properties 가 없다")
            continue
        geometry = feature.get("geometry")
        kind = properties.get("geometry_kind")
        expected = "Point" if kind == _POINT_KIND else "MultiLineString"
        geo_type = geometry.get("type") if isinstance(geometry, dict) else None
        coords = geometry.get("coordinates") if isinstance(geometry, dict) else None
        if geo_type != expected:
            errors.append(f"{where}: geometry 는 {expected} 이어야 한다 (지금 {geo_type!r})")
        if expected == "Point":
            if not _is_point_coords(coords):
                errors.append(f"{where}: 점 좌표는 [경도, 위도] 두 수여야 한다: {coords!r}")
        elif not coords:
            errors.append(f"{where}: 좌표가 비어 있다")
        if kind == _SHARED_KIND:
            ids = properties.get("section_ids")
            if not isinstance(ids, list) or not ids or properties.get("section_id") is not None:
                errors.append(f"{where}: osm-line feature 는 section_ids 만 가져야 한다")
                continue
        else:
            ids = [properties.get("section_id")]
            if "section_ids" in properties:
                errors.append(f"{where}: section_ids 는 osm-line feature 에만 둔다")
        for section_id in ids:
            if not isinstance(section_id, str) or section_id not in kinds:
                errors.append(f"{where}: lines.json 에 없는 구간 {section_id!r}")
                continue
            seen[section_id] += 1
            if kinds[section_id] != kind:
                errors.append(
                    f"{where}: 구간 {section_id} 의 geometry_kind 가 다르다 "
                    f"(lines.json {kinds[section_id]!r}, feature {kind!r})"
                )
            if line_of[section_id] != properties.get("line_id"):
                errors.append(
                    f"{where}: 구간 {section_id} 의 line_id 가 다르다 "
                    f"(lines.json {line_of[section_id]!r}, feature {properties.get('line_id')!r})"
                )
    for section_id, kind in kinds.items():
        count = seen[section_id]
        if kind in _OWN_FEATURE_KINDS or kind == _SHARED_KIND:
            if count == 0:
                errors.append(f"구간 {section_id}: geometry_kind 가 {kind} 인데 feature 가 없다")
            elif count > 1:
                errors.append(f"구간 {section_id}: feature 가 두 번 이상 나온다 ({count}번)")
        elif count:
            errors.append(f"구간 {section_id}: geometry_kind 가 {kind} 인데 feature 가 있다")
    return errors


def osm_names_of(geojson: object) -> set[str]:
    """OSM 선형 GeoJSON(new_osm.geojson)에서 노선 이름을 모은다.

    Args:
        geojson: json.load 로 읽은 FeatureCollection.

    Returns:
        feature 의 properties.name 집합. 모양이 틀린 feature 는 건너뛴다.
    """
    if not isinstance(geojson, dict) or not isinstance(geojson.get("features"), list):
        return set()
    names: set[str] = set()
    for feature in geojson["features"]:
        properties = feature.get("properties") if isinstance(feature, dict) else None
        if isinstance(properties, dict) and isinstance(properties.get("name"), str):
            names.add(properties["name"])
    return names


def summarize(doc: object) -> list[str]:
    """통과한 문서의 요약 줄을 만든다 (등급은 stage 에서 계산).

    Args:
        doc: validate 를 통과한 lines.json.

    Returns:
        사람이 읽는 요약 줄 목록.
    """
    sections = _sections(doc)
    line_count = len(doc["lines"]) if isinstance(doc, dict) else 0
    stages = Counter(int(s["stage"]) for s in sections)
    tiers = Counter(tier_label(int(s["stage"])) for s in sections)
    geometry = Counter(str(s["geometry_kind"]) for s in sections)
    with_target = sum(1 for s in sections if s["target_open"] is not None)
    return [
        f"노선 {line_count}개 · 구간 {len(sections)}개",
        "등급: " + " · ".join(f"{name} {tiers[name]}" for name in _TIER_LABELS.values()),
        "단계: " + " · ".join(f"{n}단계 {stages[n]}" for n in range(MIN_STAGE, MAX_STAGE + 1)),
        "선형: " + " · ".join(f"{kind} {geometry[kind]}" for kind in GEOMETRY_KINDS),
        f"개통 목표: 있음 {with_target} · 미정 {len(sections) - with_target}",
    ]


def _load_json(path: Path) -> object:
    """JSON 파일을 읽는다."""
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def main(argv: Sequence[str] | None = None) -> int:
    """lines.json 을 검사하고 결과를 출력한다.

    Args:
        argv: 명령줄 인자. None 이면 sys.argv 를 쓴다.

    Returns:
        통과하면 0, 오류가 있거나 파일을 읽지 못하면 1.
    """
    parser = argparse.ArgumentParser(
        prog="python -m pipeline.lines_schema", description="data/lines.json 검증"
    )
    parser.add_argument("path", type=Path, help="lines.json 경로")
    parser.add_argument("--osm", type=Path, help="osm_name 을 대조할 new_osm.geojson 경로")
    parser.add_argument(
        "--sections", type=Path, help="구간 feature 를 대조할 sections.geojson 경로"
    )
    args = parser.parse_args(argv)

    try:
        doc = _load_json(args.path)
        osm = _load_json(args.osm) if args.osm is not None else None
        sections = _load_json(args.sections) if args.sections is not None else None
    except (OSError, json.JSONDecodeError) as exc:
        print(f"읽기 실패: {exc}", file=sys.stderr)
        return 1

    errors = validate(doc)
    if osm is not None:
        errors += validate_osm_names(doc, osm_names_of(osm))
    if sections is not None:
        errors += validate_section_features(doc, sections)
    if errors:
        for message in errors:
            print(message, file=sys.stderr)
        print(f"실패: 오류 {len(errors)}개 ({args.path})", file=sys.stderr)
        return 1

    print(f"통과: {args.path}")
    for line in summarize(doc):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
