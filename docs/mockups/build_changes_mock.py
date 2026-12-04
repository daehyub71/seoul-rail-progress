"""M8 변경 강조 시안 만들기 — public/data 의 실제 선형 위에 5차 수립안 노선(예시 좌표)을 얹어 changes-ui.html 로 낸다.

시안 전용 임시 스크립트다. 수립안 노선의 좌표는 화면 모양을 보기 위한 어림값이고, 실제 값은 T8-6 에서 확인해 넣는다.
쓰기: python docs/mockups/build_changes_mock.py
"""
import json
import math
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
PUB = ROOT / "public" / "data"
TPL = pathlib.Path(__file__).with_name("changes-ui.tpl.html")
OUT = pathlib.Path(__file__).with_name("changes-ui.html")

LON0, LON1, LAT0, LAT1 = 126.38, 127.72, 37.02, 37.82
W = 1000
K = math.cos(math.radians(37.42))
H = round(W * (LAT1 - LAT0) / ((LON1 - LON0) * K))

EX_COLOR = {
    "1호선": "#2C6FCF", "2호선": "#00A84D", "3호선": "#EF7C1C", "4호선": "#00A5DE", "5호선": "#996CAC",
    "6호선": "#CD7C2F", "7호선": "#8A9A00", "8호선": "#E6186C", "9호선": "#BDB092", "신분당선": "#D4003B",
    "수인분당선": "#FABE00", "경의중앙선": "#77C4A3", "경춘선": "#0C8E72", "공항철도": "#0090D2",
    "경강선": "#3D7BE0", "서해선": "#81A914", "인천 1호선": "#7CA8D5", "인천 2호선": "#ED8B00",
}


def xy(lon, lat):
    return (round((lon - LON0) / (LON1 - LON0) * W, 1), round((LAT1 - lat) / (LAT1 - LAT0) * H, 1))


def path(lines, step=1):
    out = []
    for ln in lines:
        pts = [xy(p[0], p[1]) for p in ln]
        if step > 1 and len(pts) > 2 * step:
            pts = pts[::step] + [pts[-1]]
        kept = [pts[0]]
        for p in pts[1:]:
            if abs(p[0] - kept[-1][0]) + abs(p[1] - kept[-1][1]) >= 1.2:
                kept.append(p)
        if len(kept) < 2:
            continue
        out.append("M" + "L".join(f"{x:g} {y:g}" for x, y in kept))
    return "".join(out)


def multi(geom):
    if geom["type"] == "MultiLineString":
        return geom["coordinates"]
    return [geom["coordinates"]] if geom["type"] == "LineString" else []


# 수립안 노선의 경유지 — 시안용 어림 좌표(위도, 경도)
P = {
    "장기": (37.644, 126.667), "검단": (37.593, 126.673), "계양": (37.571, 126.737), "대장": (37.535, 126.780),
    "인천공항": (37.447, 126.452), "영종": (37.511, 126.524), "청라": (37.556, 126.625), "가정": (37.524, 126.675),
    "작전": (37.530, 126.722), "부천종합운동장": (37.505, 126.797), "광명시흥": (37.447, 126.850),
    "가산": (37.481, 126.883), "신림": (37.484, 126.930), "사당": (37.476, 126.982), "강남": (37.498, 127.028),
    "삼성": (37.509, 127.063), "잠실": (37.513, 127.100), "강동": (37.536, 127.132), "교산": (37.527, 127.200),
    "팔당": (37.523, 127.280), "수서": (37.487, 127.101), "복정": (37.470, 127.127), "모란": (37.432, 127.129),
    "경기광주": (37.399, 127.253), "곤지암": (37.351, 127.346), "이천": (37.265, 127.442), "부발": (37.260, 127.490),
    "여주": (37.283, 127.628), "원주 방면": (37.300, 127.715),
    "DMC": (37.577, 126.900), "연신내": (37.619, 126.921), "평창": (37.609, 126.975), "신내": (37.613, 127.103),
    "구리": (37.603, 127.143), "왕숙2": (37.600, 127.190), "덕소": (37.587, 127.209),
    "대곡": (37.631, 126.811), "의정부": (37.738, 127.046), "탑석": (37.733, 127.089), "풍양": (37.690, 127.185),
    "정자": (37.366, 127.108), "기흥": (37.275, 127.116), "동탄": (37.200, 127.096), "오목천": (37.243, 126.964),
    "야목": (37.261, 126.883), "초지": (37.320, 126.806), "시흥시청": (37.381, 126.806), "신천": (37.439, 126.787),
    "판교": (37.395, 127.111), "수지": (37.330, 127.075), "광교": (37.300, 127.044), "봉담": (37.217, 126.950),
}
DRAFT = [
    ("gtxd-1", "GTX-D", "scope", "1단계 · 김포 장기 ~ 부천종합운동장", [["장기", "검단", "계양", "대장", "부천종합운동장"]],
     ["장기", "부천종합운동장"]),
    ("gtxd-2", "GTX-D", "new", "1단계 · 인천공항 ~ 삼성 ~ 교산 · 원주",
     [["인천공항", "영종", "청라", "가정", "작전", "대장"],
      ["부천종합운동장", "광명시흥", "가산", "신림", "사당", "강남", "삼성", "잠실", "강동", "교산"],
      ["삼성", "수서", "복정", "모란", "경기광주", "곤지암", "이천", "부발", "여주", "원주 방면"]],
     ["인천공항", "대장", "삼성", "교산", "원주 방면"]),
    ("gtxd-3", "GTX-D", "new", "2단계 · 교산 ~ 팔당", [["교산", "팔당"]], ["팔당"]),
    ("gtxe-1", "GTX-E", "new", "1단계 · 인천공항 ~ 덕소",
     [["대장", "DMC", "연신내", "평창", "신내", "구리", "왕숙2", "덕소"]], ["DMC", "연신내", "덕소"]),
    ("gtxf-1", "GTX-F", "new", "1단계 · 교산 ~ 덕소 ~ 왕숙2", [["교산", "덕소", "왕숙2"]], ["왕숙2"]),
    ("gtxf-2", "GTX-F", "new", "2단계 · 순환 나머지 구간",
     [["왕숙2", "풍양", "탑석", "의정부", "대곡", "대장", "부천종합운동장", "신천", "시흥시청", "초지", "야목", "오목천",
       "동탄", "기흥", "정자", "교산"]], ["대곡", "의정부", "초지", "동탄", "기흥"]),
    ("gnam-1", "경기남부광역철도", "new", "서울 잠실 ~ 화성 봉담", [["잠실", "수서", "판교", "수지", "광교", "봉담"]],
     ["판교", "광교", "봉담"]),
]


def main():
    lines = json.loads((PUB / "lines.json").read_text())["lines"]
    stage = {s["id"]: (ln["name"], s) for ln in lines for s in ln["sections"]}
    ex = []
    for f in json.loads((PUB / "existing.geojson").read_text())["features"]:
        name = f["properties"]["name"]
        ex.append({"c": EX_COLOR.get(name, "#5d6675"), "d": path(multi(f["geometry"]), step=3)})
    secs = []
    for f in json.loads((PUB / "sections.geojson").read_text())["features"]:
        sid = f["properties"]["section_id"]
        if sid not in stage:
            continue
        name, s = stage[sid]
        g = 1 if s["stage"] >= 5 else 2 if s["stage"] >= 3 else 3
        secs.append({"id": sid, "n": name, "g": g, "d": path(multi(f["geometry"]), step=2)})
    draft, labels = [], {}
    for sid, name, kind, sec, legs, lab in DRAFT:
        d = "".join("M" + "L".join("%g %g" % xy(P[k][1], P[k][0]) for k in leg) for leg in legs)
        draft.append({"id": sid, "n": name, "k": kind, "s": sec, "d": d})
        for k in lab:
            labels[k] = {"t": k, "p": xy(P[k][1], P[k][0]), "of": sid}
    data = {"w": W, "h": H, "ex": ex, "secs": secs, "draft": draft, "labels": list(labels.values())}
    html = TPL.read_text().replace("/*DATA*/", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    OUT.write_text(html)
    print(OUT.name, len(html) // 1024, "KB", "기존", len(ex), "구간", len(secs), "수립안", len(draft))


if __name__ == "__main__":
    main()
