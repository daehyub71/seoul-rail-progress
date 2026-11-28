"""도식 노선도 시안 데이터 — data/lines.json 에서 격자 배치 초안을 만든다.

시안용이다. 자리는 대략의 위치를 격자에 맞춘 자동 배치이고, 구현 때 손으로 다듬는다.
좌표가 없는 끝점(지구·동 이름)은 아래 HINTS 의 대략 위치를 쓴다 — 배치 참고값일 뿐 데이터가 아니다.

사용: python docs/mockups/build_schematic_data.py  →  docs/mockups/schematic-data.json
"""

from __future__ import annotations

import csv
import json
import math
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
STATION_CSV = ROOT.parent / "basic_data2" / "station_coords_canonical.csv"
OUT = Path(__file__).with_name("schematic-data.json")

GRID = 30  # 격자 한 칸(px)
BOUNDS = (36.95, 37.90, 126.52, 127.52)  # 남, 북, 서, 동 — 밖은 가장자리에 "방면"으로 붙인다
CENTER = (37.55, 126.99)

# 좌표 없는 끝점의 대략 위치(위도, 경도) — 배치 참고값
HINTS: dict[str, tuple[float, float]] = {
    "창릉": (37.635, 126.875), "동탄": (37.200, 127.096), "인천대입구": (37.386, 126.639),
    "서화성": (37.215, 126.82), "향남": (37.13, 126.92), "원시": (37.302, 126.787),
    "평택 청북": (37.03, 126.92), "화성 향남": (37.10, 127.03), "복정역·남위례": (37.47, 127.127),
    "위례신도시": (37.478, 127.143), "부천 대장신도시": (37.54, 126.78), "양주 고읍지구": (37.80, 127.08),
    "포천 군내면": (37.89, 127.20), "석남": (37.506, 126.676), "청라국제업무단지": (37.533, 126.63),
    "고덕강일1지구": (37.565, 127.17), "남양주 왕숙·진접": (37.69, 127.19), "광교": (37.302, 127.044),
    "호매실": (37.265, 126.955), "봉담": (37.22, 126.95), "별내별가람": (37.667, 127.115),
    "오포": (37.37, 127.23), "고양시청": (37.658, 126.832), "난향동": (37.46, 126.92),
    "신월동": (37.53, 126.83), "독정": (37.585, 126.676), "고양 중산지구": (37.69, 126.78),
    "인천대공원 방면": (37.448, 126.753), "송도달빛축제공원": (37.407, 126.626), "검단신도시": (37.60, 126.67),
    "망포역·병점": (37.226, 127.045), "방교동·차량기지": (37.19, 127.12), "방교동": (37.19, 127.12),
    "한일타운 인근": (37.30, 127.00), "상대원동 성남산업단지": (37.435, 127.17), "금토동": (37.41, 127.09),
    "김포 한강2 콤팩트시티": (37.65, 126.66), "송도 8공구": (37.385, 126.62), "김포 장기": (37.645, 126.67),
    "압구정·법조타운": (37.527, 127.03), "광주 삼동": (37.41, 127.20), "양평 용문": (37.48, 127.59),
    "강원 홍천": (37.69, 127.88), "서원주": (37.33, 127.85), "안중": (36.99, 126.93),
    "포승": (36.96, 126.83), "수인분당선 어천역 부근": (37.25, 126.91), "경부고속선": (37.24, 127.02),
    "오송": (36.62, 127.33), "양촌": (37.642, 126.615), "검단오류": (37.595, 126.627),
    "동백": (37.269, 127.153), "신봉": (37.33, 127.07), "옥정": (37.82, 127.09),
    "고양 가좌지구": (37.69, 126.72), "식사지구": (37.68, 126.81), "배곧 R&D": (37.37, 126.73),
    "광교중앙": (37.288, 127.052), "용현": (37.45, 126.65), "서창": (37.43, 126.75),
    "송도국제도시": (37.39, 126.65), "연안부두": (37.45, 126.60), "영종국제도시": (37.49, 126.55),
    "이천 부발": (37.26, 127.49), "청주공항": (36.72, 127.50),
}
ALIASES = {"방교동": "방교동·차량기지"}
CSV_ALIASES = {
    "경부선": "1호선", "경인선": "1호선", "경원선": "1호선", "일산선": "3호선", "과천선": "4호선",
    "안산선": "4호선", "진접선": "4호선", "하남선": "5호선", "별내선": "8호선", "분당선": "수인분당선",
    "수인선": "수인분당선", "경의선": "경의중앙선", "중앙선": "경의중앙선", "9호선2~3단계": "9호선",
    "공항철도 1호선": "공항철도",
}
COLORS = {
    "1호선": "#2C6FCF", "2호선": "#00A84D", "3호선": "#EF7C1C", "4호선": "#00A5DE", "5호선": "#996CAC",
    "6호선": "#CD7C2F", "7호선": "#8A9A00", "8호선": "#E6186C", "9호선": "#BDB092", "신분당선": "#D4003B",
    "수인분당선": "#FABE00", "경의중앙선": "#77C4A3", "경춘선": "#0C8E72", "공항철도": "#0090D2",
    "경강선": "#3D7BE0", "서해선": "#81A914", "인천 1호선": "#7CA8D5", "인천 2호선": "#ED8B00",
    "GTX-A": "#B07AA8",
}
OTHER = "#56617A"


def norm(name: str) -> str:
    """역 이름 표기를 맞춘다(괄호 설명·끝의 '역' 제거)."""
    name = re.sub(r"\(.*?\)", "", name).strip()
    name = name[:-1] if name.endswith("역") else name
    return ALIASES.get(name, name)


def tier_of(stage: int) -> int:
    return 1 if stage in (5, 6) else 2 if stage in (3, 4) else 3


def main() -> None:
    stations: dict[str, dict[str, Any]] = {}
    with STATION_CSV.open(encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            key = norm(row["station"])
            entry = stations.setdefault(key, {"at": (float(row["lat"]), float(row["lng"])), "lines": []})
            for raw in row["lines"].split("·"):
                name = CSV_ALIASES.get(raw, raw)
                if name not in entry["lines"]:
                    entry["lines"].append(name)

    doc = json.loads((ROOT / "data" / "lines.json").read_text(encoding="utf-8"))
    south, north, west, east = BOUNDS
    scale = 2600.0
    kx = math.cos(math.radians(CENTER[0]))

    def project(lat: float, lon: float) -> tuple[float, float, bool]:
        outside = not (south <= lat <= north and west <= lon <= east)
        lat, lon = min(max(lat, south), north), min(max(lon, west), east)
        x, y = (lon - CENTER[1]) * kx * scale, (CENTER[0] - lat) * scale
        r = math.hypot(x, y)
        if r > 0:  # 도심을 넓히고 바깥을 좁힌다
            f = (r / 700.0) ** 0.62 * 700.0 / r
            x, y = x * f, y * f
        return x, y, outside

    nodes: dict[str, dict[str, Any]] = {}
    taken: dict[tuple[int, int], str] = {}

    def node(name: str, kind: str) -> str | None:
        key = norm(name)
        if key in nodes:
            if kind == "end":
                nodes[key]["kind"] = "end"
            return key
        at = stations[key]["at"] if key in stations else HINTS.get(key)
        if at is None:
            return None
        x, y, outside = project(*at)
        gx, gy = round(x / GRID), round(y / GRID)
        # 자리가 차 있으면 가까운 빈 칸으로
        for radius in range(0, 6):
            cells = [(gx + dx, gy + dy) for dx in range(-radius, radius + 1) for dy in range(-radius, radius + 1)
                     if max(abs(dx), abs(dy)) == radius]
            cells.sort(key=lambda c: (c[0] * GRID - x) ** 2 + (c[1] * GRID - y) ** 2)
            free = next((c for c in cells if c not in taken), None)
            if free is not None:
                taken[free] = key
                gx, gy = free
                break
        label = re.sub(r"\(.*?\)", "", name).strip()
        nodes[key] = {
            "id": key, "label": label + (" 방면" if outside and "방면" not in label else ""), "gx": gx, "gy": gy,
            "kind": kind, "lines": stations.get(key, {}).get("lines", []), "outside": outside,
        }
        return key

    sections: list[dict[str, Any]] = []
    missing: list[str] = []
    for line in doc["lines"]:
        for sec in line["sections"]:
            a, b = node(sec["from"], "end"), node(sec["to"], "end")
            if a is None or b is None:
                missing.append(f"{line['name']} {sec['from']}~{sec['to']}")
                continue
            path = [a]
            if a != b:
                ax, ay = nodes[a]["gx"], nodes[a]["gy"]
                bx, by = nodes[b]["gx"], nodes[b]["gy"]
                length = (bx - ax) ** 2 + (by - ay) ** 2 or 1
                mids = []
                for near in sec["nearby_stations"]:
                    key = norm(near["station"])
                    if key in (a, b) or key not in stations:
                        continue
                    mid = node(near["station"], "meet")
                    if mid is None:
                        continue
                    t = ((nodes[mid]["gx"] - ax) * (bx - ax) + (nodes[mid]["gy"] - ay) * (by - ay)) / length
                    mids.append((t, mid))
                path += [mid for _, mid in sorted(mids)] + [b]
            sections.append({
                "id": sec["id"], "line_id": line["id"], "line": line["name"], "from": sec["from"], "to": sec["to"],
                "stage": sec["stage"], "tier": tier_of(sec["stage"]), "target_open": sec["target_open"],
                "kind": sec["kind"], "as_of": sec["as_of"], "path": path,
            })

    xs = [n["gx"] for n in nodes.values()]
    ys = [n["gy"] for n in nodes.values()]
    out = {
        "as_of": doc["as_of"], "grid": GRID, "colors": COLORS, "other_color": OTHER,
        "box": [min(xs) - 2, min(ys) - 2, max(xs) + 3, max(ys) + 2],
        "nodes": list(nodes.values()), "sections": sections,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"노드 {len(nodes)} · 구간 {len(sections)} · 못 놓은 구간 {len(missing)}: {missing}")


if __name__ == "__main__":
    main()
