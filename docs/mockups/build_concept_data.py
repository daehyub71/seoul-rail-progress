"""구상 시안용 지도 데이터 만들기 — Overpass 원본(data/raw)을 가볍게 줄여 map-data.json 으로 내보낸다.

시안 전용 임시 스크립트다. 정식 파이프라인(M1)은 테스트와 함께 따로 만든다.
"""
import collections
import json
import math
import sys

RAW, OUT = sys.argv[1], sys.argv[2]

EXISTING = {
    "1호선": ("#2C6FCF", ["경부선", "경인선", "경원선", "서울 지하철 1호선", "경부제2선", "경부본선", "경원본선"]),
    "2호선": ("#00A84D", ["2호선", "성수지선", "신정지선"]),
    "3호선": ("#EF7C1C", ["3호선", "서울 지하철 3호선", "일산선"]),
    "4호선": ("#00A5DE", ["4호선", "과천선", "안산선", "안산선;수인선", "진접선"]),
    "5호선": ("#996CAC", ["5호선", "하남선", "마천지선"]),
    "6호선": ("#CD7C2F", ["6호선"]),
    "7호선": ("#8A9A00", ["7호선"]),
    "8호선": ("#E6186C", ["8호선", "별내선"]),
    "9호선": ("#BDB092", ["9호선"]),
    "신분당선": ("#D4003B", ["신분당선"]),
    "수인분당선": ("#FABE00", ["분당선", "수인선"]),
    "경의중앙선": ("#77C4A3", ["경의선", "중앙선", "용산선", "경의본선"]),
    "경춘선": ("#0C8E72", ["경춘선"]),
    "공항철도": ("#0090D2", ["인천국제공항선"]),
    "경강선": ("#3D7BE0", ["경강선"]),
    "서해선": ("#81A914", ["서해선"]),
    "인천 1호선": ("#7CA8D5", ["인천 도시철도 1호선"]),
    "인천 2호선": ("#ED8B00", ["인천 도시철도 2호선"]),
    "GTX-A (운영)": ("#B07AA8", ["수도권광역급행철도에이선"]),
    "경전철": ("#9BB83A", ["우이신설선", "신림선", "김포 골드라인", "의정부경전철", "용인경전철"]),
}
OTHER = "기타 철도"
NAME2LINE = {n: k for k, (_, ns) in EXISTING.items() for n in ns}

RENAME = {
    "수도권광역급행철도에이선": "GTX-A", "수도권광역급행철도비선": "GTX-B", "수도권광역급행철도씨선": "GTX-C",
    "서울 지하철 7호선 도봉산옥정선": "도봉산옥정선", "서울 경전철 동북선": "동북선", "위례선 지선": "위례선",
    "서울 지하철 7호선": "7호선 연장", "9호선": "9호선 연장", "신분당선": "신분당선 연장",
    "수도권 전철 1호선 동탄 연장": "1호선 동탄 연장", "서울 지하철 8호선 의정부 연장안": "8호선 의정부 연장",
    "경강선": "경강선 연장", "서해선": "서해선 연장", "별내선": "별내선 연장", "신안산선": "신안산선",
}
SKIP = {"병점기지선", "풍양", "탑석", "회천중앙역"}


def dist_m(a, b):
    x = math.radians(b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    y = math.radians(b[0] - a[0])
    return 6371000 * math.hypot(x, y)


def seg_dist_m(p, a, b):
    k = math.cos(math.radians(p[0]))
    px, py = (p[1] - a[1]) * k, p[0] - a[0]
    bx, by = (b[1] - a[1]) * k, b[0] - a[0]
    l2 = bx * bx + by * by
    t = 0 if l2 == 0 else max(0, min(1, (px * bx + py * by) / l2))
    return 111320 * math.hypot(px - t * bx, py - t * by)


def simplify(pts, tol):
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        best, idx = 0, None
        for k in range(i + 1, j):
            dd = seg_dist_m(pts[k], pts[i], pts[j])
            if dd > best:
                best, idx = dd, k
        if idx is not None and best > tol:
            keep[idx] = True
            stack += [(i, idx), (idx, j)]
    return [p for p, f in zip(pts, keep) if f]


def geom(e, tol):
    pts = [(g["lat"], g["lon"]) for g in e["geometry"]]
    return [[round(a, 5), round(b, 5)] for a, b in simplify(pts, tol)]


els = json.load(open(RAW))["elements"]
existing = collections.defaultdict(list)
river, new = [], collections.defaultdict(lambda: collections.defaultdict(list))
raw_new = collections.defaultdict(list)
stations, new_stations = [], []

for e in els:
    t = e.get("tags", {})
    if e["type"] == "node":
        nm = t.get("name")
        if not nm:
            continue
        if t.get("railway") in ("station", "halt"):
            stations.append((nm, e["lat"], e["lon"]))
        else:
            new_stations.append((nm.removesuffix("역"), e["lat"], e["lon"]))
        continue
    rw = t.get("railway")
    if t.get("waterway"):
        river.append(geom(e, 40))
    elif rw in ("subway", "rail", "light_rail"):
        existing[NAME2LINE.get(t.get("name"), OTHER)].append(geom(e, 12))
    elif rw in ("construction", "proposed"):
        nm = t.get("name")
        if not nm or nm in SKIP:
            continue
        nm = RENAME.get(nm, nm)
        od = (t.get("opening_date") or "")[:4] or None
        new[nm][(rw, od)].append(geom(e, 6))
        raw_new[nm] += [(g["lat"], g["lon"]) for g in e["geometry"]]

lines = []
for nm, secs in new.items():
    sections = []
    for (rw, od), ways in secs.items():
        longest = max(ways, key=len)
        sections.append({"kind": rw, "open": od, "lines": ways, "mid": longest[len(longest) // 2]})
    sections.sort(key=lambda s: (s["kind"] != "construction", s["open"] or "9999"))
    pts = raw_new[nm]
    near = {}
    for snm, la, lo in stations + new_stations:
        if snm in near:
            continue
        if any(abs(la - p[0]) < 0.003 and abs(lo - p[1]) < 0.004 for p in pts):
            dm = min(seg_dist_m((la, lo), pts[i], pts[i + 1]) for i in range(len(pts) - 1)
                     if dist_m(pts[i], pts[i + 1]) < 3000)
            if dm < 180:
                near[snm] = [round(la, 5), round(lo, 5)]
    lines.append({"name": nm, "sections": sections, "stations": [{"name": k, "at": v} for k, v in near.items()]})
lines.sort(key=lambda l: l["name"])

out = {
    "asOf": "2026-11-28",
    "existing": [{"name": k, "color": EXISTING[k][0], "lines": existing[k]} for k in EXISTING if existing[k]]
    + [{"name": OTHER, "color": "#56617A", "lines": existing[OTHER]}],
    "river": river,
    "newLines": lines,
}
json.dump(out, open(OUT, "w"), ensure_ascii=False, separators=(",", ":"))
print(len(lines), "new lines;", sum(len(l["sections"]) for l in lines), "sections")
for l in lines:
    print(" ", l["name"], [(s["kind"], s["open"], len(s["lines"])) for s in l["sections"]], len(l["stations"]), "stations")
