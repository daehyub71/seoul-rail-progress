"""도식 노선도 파이프라인 — 구간을 격자 위의 노드 경로로 바꾼다.

입력은 data/lines.json(구간), 운영 역 CSV(역 좌표·노선), data/schematic_hints.json
(대략 위치·이름 별칭·격자 수동 자리)이다. 출력은 public/data/schematic.json.

순수 함수는 파일을 읽지 않는다. 파일 입출력은 main 에서만 한다.

사용: venv/bin/python -m pipeline.schematic [--root .] [--stations-csv PATH] [--out PATH] [--check]
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from pipeline.export import dumps_stable, write_text_stable
from pipeline.schema import LatLon, Station
from pipeline.transfers import load_existing_stations

GRID: Final[int] = 30  # 격자 한 칸(px)
# 남, 북, 서, 동 — 밖의 역은 가장자리에 "방면"으로 붙인다
# 인천공항(126.45)까지 수도권 안으로 본다 — 서쪽 경계를 넓히면 기존 노드는 그대로다
BOUNDS: Final[tuple[float, float, float, float]] = (36.95, 37.90, 126.44, 127.52)
CENTER: Final[LatLon] = (37.55, 126.99)
SCALE: Final[float] = 2600.0
# 이 반경(px) 밖은 안쪽으로 압축한다 — 도심을 넓히고 바깥을 좁힌다
COMPRESS_RADIUS: Final[float] = 700.0
COMPRESS_EXP: Final[float] = 0.62
MAX_RING: Final[int] = 20  # 빈 칸을 찾을 최대 고리 반경
KINDS: Final[tuple[str, ...]] = ("end", "meet")
DEFAULT_STATIONS_CSV: Final[str] = "../basic_data2/station_coords_canonical.csv"
DEFAULT_OUT: Final[str] = "public/data/schematic.json"

Cell = tuple[int, int]

_PAREN_RE: Final[re.Pattern[str]] = re.compile(r"\(.*?\)")
_STATION_SUFFIX: Final[str] = "역"
_DIRECTION_SUFFIX: Final[str] = " 방면"
# 운영 역 CSV 의 노선 이름 → 웹 화면 표시 이름
_CSV_LINE_ALIASES: Final[dict[str, str]] = {
    "경부선": "1호선", "경인선": "1호선", "경원선": "1호선", "일산선": "3호선", "과천선": "4호선",
    "안산선": "4호선", "진접선": "4호선", "하남선": "5호선", "별내선": "8호선",
    "분당선": "수인분당선",
    "수인선": "수인분당선", "경의선": "경의중앙선", "중앙선": "경의중앙선", "9호선2~3단계": "9호선",
    "공항철도 1호선": "공항철도",
}


@dataclass
class StationEntry:
    """정규화한 이름 하나에 묶인 운영 역 정보.

    Attributes:
        lat: 위도(같은 이름이 여러 줄이면 파일 순서에서 처음 줄).
        lon: 경도.
        lines: 화면 표시 노선 이름, 등장 순서대로 중복 없이.
    """

    lat: float
    lon: float
    lines: list[str] = field(default_factory=list)


def norm_name(name: str, aliases: Mapping[str, str]) -> str:
    """역 이름을 노드 id 로 쓸 수 있게 정규화한다.

    순서: 이름 전체가 별칭에 있으면 그 값. 아니면 괄호와 그 안의 글자 제거 → 양끝 공백 제거 →
    끝의 "역" 제거 → 별칭 적용.

    Args:
        name: 원본 역(또는 구간 끝점) 이름.
        aliases: 이름 → 같은 자리로 묶을 이름.

    Returns:
        정규화한 이름. 예: "다솔역(가상대입구)" → "다솔".
    """
    whole = name.strip()
    if whole in aliases:  # 괄호까지 적은 별칭 — 같은 이름의 다른 역과 가른다(예: "한양대(안산)")
        return aliases[whole]
    text = _PAREN_RE.sub("", name).strip()
    if len(text) > len(_STATION_SUFFIX) and text.endswith(_STATION_SUFFIX):
        text = text[: -len(_STATION_SUFFIX)].strip()
    return aliases.get(text, text)


def display_line_name(raw: str) -> str:
    """운영 역 CSV 의 노선 이름을 화면 표시 이름으로 바꾼다.

    Args:
        raw: CSV 의 노선 이름.

    Returns:
        별칭표에 있으면 그 이름, 없으면 raw 그대로.
    """
    return _CSV_LINE_ALIASES.get(raw, raw)


def project(lat: float, lon: float) -> tuple[float, float, bool]:
    """위경도를 격자 계산용 평면 좌표(px)로 바꾼다.

    경계 밖이면 경계 안으로 끌어와 좌표를 구하고 outside 를 True 로 한다.
    도심을 넓히려고 중심에서 먼 점은 안쪽으로 압축한다.

    Args:
        lat: 위도.
        lon: 경도.

    Returns:
        (x, y, outside). y 는 남쪽이 양수다(화면 좌표).
    """
    south, north, west, east = BOUNDS
    outside = not (south <= lat <= north and west <= lon <= east)
    lat = min(max(lat, south), north)
    lon = min(max(lon, west), east)
    kx = math.cos(math.radians(CENTER[0]))
    x = (lon - CENTER[1]) * kx * SCALE
    y = (CENTER[0] - lat) * SCALE
    r = math.hypot(x, y)
    if r > 0:
        f = (r / COMPRESS_RADIUS) ** COMPRESS_EXP * COMPRESS_RADIUS / r
        x, y = x * f, y * f
    return x, y, outside


def place(x: float, y: float, taken: Collection[Cell]) -> Cell:
    """평면 좌표에 가장 가까운 빈 격자 칸을 고른다.

    반올림한 칸부터 고리 반경을 키우며 찾는다. 같은 거리면 (gx, gy) 순서로 고른다.

    Args:
        x: 평면 x(px).
        y: 평면 y(px).
        taken: 이미 쓰인 칸.

    Returns:
        (gx, gy).

    Raises:
        ValueError: MAX_RING 안에 빈 칸이 없을 때.
    """
    cx, cy = round(x / GRID), round(y / GRID)
    for radius in range(MAX_RING + 1):
        ring = [
            (cx + dx, cy + dy)
            for dx in range(-radius, radius + 1)
            for dy in range(-radius, radius + 1)
            if max(abs(dx), abs(dy)) == radius
        ]
        ring.sort(key=lambda c: ((c[0] * GRID - x) ** 2 + (c[1] * GRID - y) ** 2, c))
        for cell in ring:
            if cell not in taken:
                return cell
    raise ValueError(f"빈 격자 칸을 찾지 못했다: ({x:.1f}, {y:.1f})")


def index_stations(
    stations: Sequence[Station], aliases: Mapping[str, str]
) -> dict[str, StationEntry]:
    """운영 역을 정규화한 이름으로 묶는다.

    같은 이름의 줄은 노선을 합친다. 좌표는 파일 순서에서 처음 줄을 쓴다.

    Args:
        stations: 운영 역 목록(파일 순서).
        aliases: 이름 별칭.

    Returns:
        정규화 이름 → StationEntry. 삽입 순서는 입력 순서를 따른다.
    """
    index: dict[str, StationEntry] = {}
    for station in stations:
        key = norm_name(station.name, aliases)
        entry = index.get(key)
        if entry is None:
            entry = StationEntry(station.lat, station.lon, [])
            index[key] = entry
        for raw in station.lines:
            line = display_line_name(raw)
            if line not in entry.lines:
                entry.lines.append(line)
    return index


def _label(name: str, outside: bool) -> str:
    """화면에 쓸 이름표. 괄호 부기는 뺀다. 경계 밖이면 방면을 붙인다."""
    label = _PAREN_RE.sub("", name).strip()
    if outside and "방면" not in label:
        label += _DIRECTION_SUFFIX
    return label


class _Layout:
    """노드 배치 상태. 입력은 생성자에서 받고 파일을 읽지 않는다."""

    def __init__(
        self,
        aliases: Mapping[str, str],
        index: Mapping[str, StationEntry],
        approx: Mapping[str, LatLon],
        fixed: Mapping[str, Cell],
    ) -> None:
        self.aliases = aliases
        self.index = index
        self.approx = approx
        self.fixed = fixed
        self.taken: set[Cell] = set(fixed.values())
        self.nodes: dict[str, dict[str, Any]] = {}

    def node(self, name: str, kind: str) -> str | None:
        """이름의 노드를 만들거나 기존 노드를 돌려준다. 위치를 모르면 None."""
        key = norm_name(name, self.aliases)
        if key in self.nodes:
            if kind == "end":
                self.nodes[key]["kind"] = "end"
            return key
        entry = self.index.get(key)
        at: LatLon | None
        if entry is not None:
            at = (entry.lat, entry.lon)
            lines = list(entry.lines)
        elif key in self.approx:
            at = self.approx[key]
            lines = []
        elif key in self.fixed:
            at = None
            lines = []
        else:
            return None

        if at is None:
            cell = self.fixed[key]
            outside = False
        else:
            x, y, outside = project(*at)
            cell = self.fixed[key] if key in self.fixed else place(x, y, self.taken)
        self.taken.add(cell)
        self.nodes[key] = {
            "id": key,
            "label": _label(name, outside),
            "gx": cell[0],
            "gy": cell[1],
            "kind": kind,
            "lines": lines,
            "outside": outside,
        }
        return key

    def undecided_node(self, plan_name: str, near_station: str) -> str | None:
        """위치 미정 경유지의 노드 — 운영 역 노드와 따로 둔다.

        같은 역을 지나는 다른 구간과 섞지 않는다.

        자리는 개략 선이 임시로 지나는 운영 역 근처 빈 칸.
        이름표는 노선도 이름, 만나는 노선은 없다.
        """
        key = f"{plan_name} (위치 미정)"
        if key in self.nodes:
            return key
        entry = self.index.get(norm_name(near_station, self.aliases))
        if entry is None:
            return None
        x, y, outside = project(entry.lat, entry.lon)
        cell = self.fixed[key] if key in self.fixed else place(x, y, self.taken)
        self.taken.add(cell)
        self.nodes[key] = {
            "id": key,
            "label": plan_name,
            "gx": cell[0],
            "gy": cell[1],
            "kind": "meet",
            "lines": [],
            "outside": outside,
            "undecided": True,
        }
        return key

    def cell_of(self, node_id: str) -> Cell:
        """노드의 격자 칸."""
        node = self.nodes[node_id]
        return int(node["gx"]), int(node["gy"])


def _section_path(
    layout: _Layout, section: Mapping[str, Any], aliases: Mapping[str, str]
) -> list[str]:
    """구간 한 개의 노드 경로. from → 중간 역(선형을 따라간 순서) → to."""
    sec_id = section["id"]
    a = layout.node(section["from"], "end")
    b = layout.node(section["to"], "end")
    if a is None or b is None:
        raise ValueError(
            f"구간 {sec_id} ({section['from']}~{section['to']}): 끝점 위치를 정할 수 없다"
        )
    if a == b:
        return [a]

    ax, ay = layout.cell_of(a)
    mids: list[tuple[int, str]] = []
    seen: set[str] = set()
    for near in section.get("nearby_stations", []):
        if near.get("position") == "undecided":
            mid = layout.undecided_node(str(near["plan_name"]), near["station"])
            if mid is not None and mid not in seen:
                seen.add(mid)
                mx, my = layout.cell_of(mid)
                mids.append(((mx - ax) ** 2 + (my - ay) ** 2, mid))
            continue
        key = norm_name(near["station"], aliases)
        if key in (a, b) or key not in layout.index or key in seen:
            continue
        seen.add(key)
        mid = layout.node(near["station"], "meet")
        if mid is None:
            continue
        mx, my = layout.cell_of(mid)
        mids.append(((mx - ax) ** 2 + (my - ay) ** 2, mid))
    # nearby_stations 는 선형을 따라간 순서로 적혀 있다 — 그 순서를 지킨다(격자 위에서 다시
    # 줄 세우면 굽은 노선에서 순서가 뒤바뀐다). 목록의 끝이 from 에 더 가까우면 to 쪽에서
    # 시작한 목록이므로 통째로 뒤집는다.
    if len(mids) > 1 and mids[0][0] > mids[-1][0]:
        mids.reverse()
    return [a, *(mid for _, mid in mids), b]


def build_schematic(
    lines_doc: Mapping[str, Any], stations: Sequence[Station], hints: Mapping[str, Any]
) -> dict[str, Any]:
    """도식 노선도 문서 한 벌을 만든다.

    positions 에 든 노드는 그 격자 칸을 먼저 잡고, 나머지는 빈 칸을 찾아 놓는다.
    구간마다 끝점을 노드로 놓고, 구간 안의 운영 역을 from → to 순서로 경로에 넣는다.

    Args:
        lines_doc: data/lines.json 의 내용.
        stations: 운영 역 목록.
        hints: data/schematic_hints.json 의 내용(approx·aliases·positions).

    Returns:
        {"grid", "box", "nodes", "sections"} 형태의 dict.

    Raises:
        ValueError: 끝점 위치를 정할 수 없는 구간이 있거나, 수동 자리가 겹칠 때.
    """
    aliases: dict[str, str] = dict(hints.get("aliases", {}))
    approx: dict[str, LatLon] = {
        norm_name(k, aliases): (float(v[0]), float(v[1]))
        for k, v in hints.get("approx", {}).items()
    }
    fixed: dict[str, Cell] = {}
    used: dict[Cell, str] = {}
    for raw_id, cell in hints.get("positions", {}).items():
        key = norm_name(raw_id, aliases)
        target = (int(cell[0]), int(cell[1]))
        if target in used:
            raise ValueError(f"수동 자리가 겹친다: {raw_id} 와 {used[target]} → {target}")
        used[target] = key
        fixed[key] = target

    layout = _Layout(aliases, index_stations(stations, aliases), approx, fixed)
    sections: list[dict[str, Any]] = []
    for line in lines_doc["lines"]:
        for sec in line["sections"]:
            path = _section_path(layout, sec, aliases)
            sections.append({"section_id": sec["id"], "line_id": line["id"], "path": path})

    nodes = list(layout.nodes.values())
    if nodes:
        xs = [int(n["gx"]) for n in nodes]
        ys = [int(n["gy"]) for n in nodes]
        box = [min(xs) - 2, min(ys) - 2, max(xs) + 3, max(ys) + 2]
    else:
        box = [0, 0, 0, 0]
    return {"grid": GRID, "box": box, "nodes": nodes, "sections": sections}


def validate_schematic(doc: Mapping[str, Any], lines_doc: Mapping[str, Any]) -> list[str]:
    """출력 문서를 검사해 문제 목록을 돌려준다. 문제가 없으면 빈 목록.

    검사: 노드 id 중복, kind 값, 같은 격자 칸 중복, 경로의 모르는 노드,
    lines.json 과 비교한 구간 누락·중복·모르는 구간.

    Args:
        doc: build_schematic 이 만든 문서(또는 파일에서 읽은 것).
        lines_doc: data/lines.json 의 내용.

    Returns:
        사람이 읽을 문제 설명 목록.
    """
    problems: list[str] = []
    nodes: list[Mapping[str, Any]] = list(doc.get("nodes", []))
    node_ids: set[str] = set()
    cells: dict[Cell, str] = {}
    for node in nodes:
        nid = str(node.get("id"))
        if nid in node_ids:
            problems.append(f"노드 id 중복: {nid}")
        node_ids.add(nid)
        if node.get("kind") not in KINDS:
            problems.append(f"노드 {nid}: kind 가 잘못됐다: {node.get('kind')!r}")
        cell = (int(node.get("gx", 0)), int(node.get("gy", 0)))
        if cell in cells:
            problems.append(f"격자 칸 중복: {cell} — {cells[cell]}, {nid}")
        else:
            cells[cell] = nid

    sections: list[Mapping[str, Any]] = list(doc.get("sections", []))
    actual = Counter(str(s.get("section_id")) for s in sections)
    expected = Counter(
        str(sec["id"]) for line in lines_doc["lines"] for sec in line["sections"]
    )
    for sid in sorted(expected):
        if actual[sid] == 0:
            problems.append(f"구간 {sid}: 출력에 없다")
        elif actual[sid] > 1:
            problems.append(f"구간 {sid}: 출력에 {actual[sid]}번 중복")
    for sid in sorted(actual):
        if sid not in expected:
            problems.append(f"구간 {sid}: lines.json 에 없는 구간")
    for section in sections:
        for nid in section.get("path", []):
            if nid not in node_ids:
                problems.append(f"구간 {section.get('section_id')}: 모르는 노드 {nid}")
    return problems


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="pipeline.schematic",
        description="구간 → 도식 노선도 격자 데이터(public/data/schematic.json).",
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="프로젝트 루트(입력 위치)")
    parser.add_argument(
        "--stations-csv",
        type=Path,
        default=Path(DEFAULT_STATIONS_CSV),
        help="운영 역 CSV (상대 경로는 --root 기준, 읽기만 한다)",
    )
    parser.add_argument(
        "--out", type=Path, default=Path(DEFAULT_OUT), help="출력 파일 (상대 경로는 --root 기준)"
    )
    parser.add_argument(
        "--check", action="store_true", help="기존 출력만 검증한다(다시 쓰지 않는다)"
    )
    return parser.parse_args(argv)


def _resolve(root: Path, path: Path) -> Path:
    return path if path.is_absolute() else root / path


def main(argv: Sequence[str] | None = None) -> int:
    """명령줄 진입점.

    검증을 통과해야만 파일을 쓴다. --check 는 기존 파일만 검증한다.

    Args:
        argv: 인자 목록. None 이면 sys.argv.

    Returns:
        종료 코드. 0 은 성공, 1 은 읽기 실패·내용 오류·검증 실패.
    """
    args = _parse_args(argv)
    root: Path = args.root
    out_path = _resolve(root, args.out)
    try:
        lines_text = (root / "data/lines.json").read_text(encoding="utf-8")
        lines_doc: dict[str, Any] = json.loads(lines_text)
        if args.check:
            doc: dict[str, Any] = json.loads(out_path.read_text(encoding="utf-8"))
        else:
            hints: dict[str, Any] = json.loads(
                (root / "data/schematic_hints.json").read_text(encoding="utf-8")
            )
            stations = load_existing_stations(_resolve(root, args.stations_csv))
            doc = build_schematic(lines_doc, stations, hints)
    except (OSError, ValueError, KeyError) as exc:
        print(f"오류: {exc}", file=sys.stderr)
        return 1

    problems = validate_schematic(doc, lines_doc)
    if problems:
        for problem in problems:
            print(problem)
        return 1
    counts = f"노드 {len(doc['nodes'])} · 구간 {len(doc['sections'])}"
    if args.check:
        print(f"검증 통과: {counts}")
        return 0
    write_text_stable(out_path, dumps_stable(doc))
    print(f"{counts} → {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
