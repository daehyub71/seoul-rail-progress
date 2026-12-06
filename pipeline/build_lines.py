"""대조 결과를 병합해 data/lines.json 과 구간 선형을 만든다 (TASKS T2-4).

    venv/bin/python -m pipeline.build_lines --as-of 2026-11-28

입력 (읽기만 한다):
    research/verify-part-*.json     — 출처 대조 행. verified=true 인 행만 싣는다
    research/youtube-<기준일>.json   — 있으면 노선별 영상
                                      {"<노선 id>": [{title,channel,url,published}]}
    public/data/new_osm.geojson     — OSM 공사·계획 선형 묶음 (pipeline.main 산출물)
    public/data/stations.json       — OSM 역 좌표 (경계·시종점 역 찾기)
    ../basic_data2/station_coords_canonical.csv — 운영 역 좌표와 노선 (가까운 역 찾기)

산출물:
    data/lines.json                 — 노선 → 구간. 손으로 고치지 않고 이 모듈로 다시 만든다
    public/data/lines.json          — 위 파일의 사본 (웹이 읽는다)
    public/data/sections.geojson    — 구간 선형
    research/unverified-<기준일>.md  — verified=false 인 행 목록

구간 값(단계·개통 목표·출처·기준일)은 대조 행을 그대로 옮긴다. 이 모듈이 정하는 것은
구간 id, 선형(geometry_kind·osm_name), 가까운 운영 역(nearby_stations)뿐이다.
현재 시각을 쓰지 않으므로 같은 입력이면 바이트까지 같은 출력이다.
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Literal

from pipeline import lines_schema
from pipeline.approx import approx_line
from pipeline.export import (
    dumps_stable,
    feature_collection,
    multiline_feature,
    point_feature,
    write_text_stable,
)
from pipeline.geometry import dist_m, length_m, one_direction, point_segment_dist_m, split_at
from pipeline.schema import LatLon, MultiLine, Station
from pipeline.transfers import load_existing_stations, normalize_station_name, stations_near_line

# 같은 선로 묶음(상·하행)으로 보는 거리. 실측(2026-11-28): 두 선 사이 간격의 최댓값이
# 대부분 60 m 아래, GTX-B 93 m · GTX-C 84 m · OSM 경강선(월곶~판교) 170 m.
PAIR_TOL_M: Final[float] = 200.0
# 구간 경계 역이 선형에서 떨어져 있어도 되는 거리 — 넘으면 자르지 않는다
BOUNDARY_TOL_M: Final[float] = 300.0
# 구간의 시·종점 역이 선형에서 이보다 멀면 그 OSM 선은 구간을 덮지 않는다고 본다.
# 한 역 간격쯤으로 잡았다: 도봉산옥정선은 OSM 선이 장암역 쪽에서 시작해 도봉산역이 1.16 km
# 떨어져 있고(사이는 운영 중인 7호선), 덮지 않는 사례는 2.2 km 부터다(서해선 서화성역).
END_COVER_M: Final[float] = 1500.0
# 시·종점만으로 OSM 선과 구간을 잇는 근거("ends")로 삼을 때의 거리
ENDS_EVIDENCE_M: Final[float] = 600.0
# 가까운 운영 역으로 보는 거리
NEARBY_M: Final[float] = 150.0
# 점 2개로 이은 직선이 이보다 길면 실제 선형이 아니라 표시일 뿐이다.
# 실측: 1.8 km 직선은 살리고 6.9 km·7.1 km 직선은 뺀다.
LONG_STRAIGHT_M: Final[float] = 5000.0

DEFAULT_STATIONS_CSV: Final[str] = "../basic_data2/station_coords_canonical.csv"

Evidence = Literal["name", "text", "ends", "tag"]

_WS_RE: Final[re.Pattern[str]] = re.compile(r"\s")
_STATION_SUFFIX: Final[str] = "역"
_NAME_SEPARATOR: Final[str] = "·"


@dataclass(frozen=True, slots=True)
class OsmLink:
    """대조 행 하나 ↔ OSM 선형 묶음.

    Attributes:
        line: 그 행의 노선 이름. 행 번호가 밀려 엉뚱한 행을 가리키지 않는지 확인하는 데 쓴다.
        osm_name: new_osm.geojson 의 노선 이름.
        evidence: 잇는 근거.
            name — 노선 이름이 OSM 이름과 같다(공백 무시). 실행 때 확인한다.
            text — 대조 행의 글(단계 근거·메모·달라진 점·출처 제목)에 phrase 가 나온다.
                실행 때 확인한다.
            ends — 구간의 시점·종점 역이 모두 OSM 선에서 ENDS_EVIDENCE_M 안이다. 실행 때 확인.
            tag  — OSM 원본 태그로 판단했다. 근거는 대응표의 주석에 적는다(실행 때 확인하지 않음).
        phrase: evidence 가 text 일 때 행의 글에서 찾을 문구.
        osm_kinds: OSM 태그(construction·proposed)로 묶음을 고른다. 비어 있으면 그 이름 전부.
        partial: OSM 선이 구간의 일부만 덮는다고 보는 대응. 시·종점 가운데 선에서 떨어진 끝이
            있으면 덮은 만큼만 그리고 osm-partial 로 적는다. 아니면 떨어진 끝은 none 이다.
    """

    line: str
    osm_name: str
    evidence: Evidence
    phrase: str = ""
    osm_kinds: tuple[str, ...] = ()
    partial: bool = False


@dataclass(frozen=True, slots=True)
class SplitPlan:
    """한 OSM 선을 여러 구간으로 자르는 계획.

    Attributes:
        osm_name: 자를 OSM 노선 이름.
        start: 경로의 시작 쪽 역 이름 — 이 역에 가까운 끝이 앞이 되도록 선의 방향을 맞춘다.
        cuts: 경계 역 이름, 경로 순서대로.
        rows: 조각마다 그 조각을 갖는 대조 행 번호 (cuts 수 + 1개).
            같은 행이 여러 조각을 가질 수 있고, None 이면 그 조각은 어느 구간에도 주지 않는다.
    """

    osm_name: str
    start: str
    cuts: tuple[str, ...]
    rows: tuple[int | None, ...]


@dataclass(frozen=True, slots=True)
class BuildConfig:
    """병합 설정 — 슬러그 표와 OSM 대응표.

    Attributes:
        slugs: 노선 이름 → 노선 id(ASCII 슬러그).
        links: 대조 행 번호 → OSM 선형 묶음. 없는 행은 선형이 없다(none).
        plans: 여러 구간이 한 OSM 선을 함께 쓸 때 자르는 계획.
    """

    slugs: Mapping[str, str]
    links: Mapping[int, OsmLink]
    plans: tuple[SplitPlan, ...] = ()


@dataclass(frozen=True, slots=True)
class BuildInputs:
    """병합 입력.

    Attributes:
        rows: 대조 행 전부 (verify-part-*.json 을 합친 것).
        osm: new_osm.geojson 내용.
        stations: 역 이름으로 좌표를 찾을 때 쓰는 역 (운영·공사·계획).
        operating: 운영 역과 그 노선 — 가까운 역(nearby_stations) 후보.
        videos: 노선 id → 영상 목록.
        as_of: 기준일 "YYYY-MM-DD".
        point_stations: 역 하나짜리 구간의 좌표를 찾는 묶음들, 앞의 묶음이 먼저 쓰인다
            (신규 역 → 운영 역).
    """

    rows: Sequence[Mapping[str, Any]]
    osm: Mapping[str, Any]
    stations: Sequence[Station]
    operating: Sequence[Station]
    videos: Mapping[str, Sequence[Mapping[str, Any]]]
    as_of: str
    point_stations: Sequence[Sequence[Station]] = ()


@dataclass(frozen=True, slots=True)
class BuildResult:
    """병합 결과.

    Attributes:
        doc: lines.json 내용.
        sections: sections.geojson 내용 (FeatureCollection).
        unverified_md: 미확인 목록 마크다운.
        report: 사람이 읽는 보고 줄 (구간별 선형 판정과 이유).
    """

    doc: dict[str, Any]
    sections: dict[str, Any]
    unverified_md: str
    report: list[str] = field(default_factory=list)


SLUGS: Final[dict[str, str]] = {
    "GTX-A": "gtx-a", "GTX-B": "gtx-b", "GTX-C": "gtx-c", "신안산선": "sinansan",
    "서해선": "seohae", "동북선": "dongbuk", "위례선": "wirye", "위례신사선": "wirye-sinsa",
    "대장홍대선": "daejang-hongdae", "동탄인덕원선": "dongtan-indeogwon",
    "월곶판교선": "wolgot-pangyo", "7호선 연장": "line7-ext", "9호선 연장": "line9-ext",
    "신분당선 연장": "sinbundang-ext", "3호선 연장": "line3-ext",
    "수도권 전철 1호선 연장": "line1-ext", "8호선 연장": "line8-ext", "판교오포선": "pangyo-opo",
    "고양은평선": "goyang-eunpyeong", "서부선": "seobu", "면목선": "myeonmok", "난곡선": "nangok",
    "목동선": "mokdong", "강북횡단선": "gangbuk-hoengdan", "인천 2호선 연장": "incheon2-ext",
    "인천 순환3호선": "incheon-loop3", "동탄 트램": "dongtan-tram",
    "수원 도시철도 1호선": "suwon1",
    "성남 도시철도 1호선": "seongnam1", "성남 도시철도 2호선": "seongnam2",
    "우이신설선 연장": "ui-sinseol-ext", "5호선 연장": "line5-ext",
    "인천 1호선 연장": "incheon1-ext",
    "서부권 광역급행철도": "seobu-express", "GTX-D": "gtx-d",
    "GTX-E": "gtx-e", "GTX-F": "gtx-f", "경기남부광역철도": "gyeonggi-nambu",
    "수서고속선 2복선화": "suseo-hsr-quad", "경부선 3복선화": "gyeongbu-triple",
    "경강선 2복선화": "gyeonggang-quad", "경원선 전철화": "gyeongwon-elec",
    "위례과천선": "wirye-gwacheon",
    "위례삼동선": "wirye-samdong", "용문홍천선": "yongmun-hongcheon",
    "수인분당선 연장": "suin-bundang-ext", "수서광주선": "suseo-gwangju",
    "경강선 연장": "gyeonggang-ext", "포승평택선": "poseung-pyeongtaek",
    "인천발 KTX 직결선": "incheon-ktx", "수원발 KTX 직결선": "suwon-ktx",
    "경부고속선 2복선화": "gyeongbu-hsr-quad", "김포골드라인 학운 연장": "gimpo-gold-hagun-ext",
    "동백신봉선": "dongbaek-sinbong", "덕정옥정선": "deokjeong-okjeong",
    "가좌식사선": "gajwa-siksa",
    "대곡고양시청식사선": "daegok-goyang-siksa", "월곶배곧선": "wolgot-baegot",
    "용인경전철 광교 연장": "yongin-everline-gwanggyo-ext", "용현서창선": "yonghyeon-seochang",
    "송도트램": "songdo-tram", "부평연안부두선": "bupyeong-yeonanbudu",
    "영종트램": "yeongjong-tram",
    "가좌송도선": "gajwa-songdo", "평택부발선": "pyeongtaek-bubal",
    "동탄청주공항 광역철도": "dongtan-cheongju-airport",
}  # fmt: skip

# 대조 행 번호 → OSM 선형 묶음 (기준: research/verify-part-0~2.json, new_osm.geojson 2026-11-28).
# 여기 없는 행은 선형이 없다. 잇지 않은 것과 그 이유:
#   1·2 GTX-A 삼성역·창릉역 — 역 하나(시점=종점)라 대응표 없이 역 좌표 한 점(point)으로 본다.
#   11 서해선 평택 청북~화성 향남 — OSM "서해선-경부고속선 연결선"은 점 2개로 이은 6.9 km
#     직선이라 실제 선형이 아니다(LONG_STRAIGHT_M). 대응은 두되 선이 남지 않아 none.
#   3 GTX-A 동탄~평택지제, 9 신안산선 서화성~향남, 26·27 신분당선 호매실~봉담·용산~삼송
#     — 같은 이름의 OSM 선이 있지만 그 구간 자리에 선이 없다.
#   42·43 동탄 트램 — OSM 에 "동탄트램 1·2·3호선"(계획, 태그 없음)이 있으나 어느 선이 1단계·2단계
#     인지 대조 글에도 OSM 태그에도 없고, 망포역·병점역은 5 km, 오산역은 3 km 떨어져 있다.
#   56 경강선 연장 여주~서원주 — OSM "경강선"(공사)은 월곶~판교에 있다(17번 행). 여주 쪽 선은 없다.
#   58 인천발 KTX 직결선 — OSM "화성고속연결선"이 어천역을 지나지만 그 이름이 대조 글에 없고
#     종점("경부고속선")은 역이 아니라 확인할 수 없다. 후보로만 보고한다.
#   OSM "8호선 의정부 연장"·"수색-광명 고속철도"·"시흥연결선"·"1호선 동탄 연장"·신안산선(계획,
#     여의도~서울역 — 8번 행은 미확인)은 대응하는 확인된 구간이 없다.
OSM_LINKS: Final[dict[int, OsmLink]] = {
    0: OsmLink("GTX-A", "GTX-A", "name"),
    # 4번(인천대입구~마석): 원본 이름 "GTX-B"(공사)와 같다. 용산역에서 잘라 앞 토막만 덮는다
    4: OsmLink("GTX-B", "GTX-B", "name", partial=True),
    5: OsmLink("GTX-B", "GTX-B", "name"),
    # 6번(덕정~수원): 원본 이름 "GTX-C"(공사)와 같다. 선이 구간 일부만 덮는다
    6: OsmLink("GTX-C", "GTX-C", "name", partial=True),
    # OSM 신안산선은 공사(한양대~여의도·분기)와 계획(여의도~서울역) 두 묶음이다
    7: OsmLink("신안산선", "신안산선", "name", osm_kinds=("construction",)),
    # OSM 원본 이름이 "서해선"(공사)이다 — naming.py 가 "서해선 연장"으로 바꿔 적는다
    # 10번(서화성~원시): 선이 구간 일부만 덮는다
    10: OsmLink("서해선", "서해선 연장", "tag", partial=True),
    # 11번 메모: 문서 표기는 '서해선~경부고속선 연결철도/연결선' — OSM 이름과 물결표·붙임표만 다르다
    11: OsmLink(
        "서해선", "서해선-경부고속선 연결선", "text", phrase="서해선~경부고속선 연결철도/연결선"
    ),
    12: OsmLink("동북선", "동북선", "name"),
    # 13번(마천~복정·남위례): 원본 이름 "위례선"과 같다. 선이 구간 일부만 덮는다
    13: OsmLink("위례선", "위례선", "name", partial=True),
    15: OsmLink("대장홍대선", "대장홍대선", "name"),
    16: OsmLink("동탄인덕원선", "동탄인덕원선", "name"),
    # OSM 원본 이름은 "경강선"(공사)이고 선의 두 끝이 월곶역(133 m)·판교역(501 m)이다
    17: OsmLink("월곶판교선", "경강선 연장", "ends"),
    # OSM 원본 이름 "서울 지하철 7호선 도봉산옥정선"(alt_name "서울 지하철 7호선 도봉산-포천선"),
    # 18번 출처 제목 '도봉산~옥정 광역철도'
    18: OsmLink("7호선 연장", "도봉산옥정선", "tag"),
    19: OsmLink("7호선 연장", "옥정포천선", "text", phrase="옥정포천선"),
    # OSM 원본 이름 "서울 지하철 7호선"(공사) — 석남~청라국제도시 선이다
    20: OsmLink("7호선 연장", "7호선 연장", "name"),
    21: OsmLink("7호선 연장", "7호선 연장", "name"),
    22: OsmLink("9호선 연장", "9호선 연장", "name"),
    23: OsmLink("9호선 연장", "강동하남남양주선", "text", phrase="강동하남남양주선"),
    # OSM 신분당선은 공사(호매실~광교)와 계획(용산~신사) 두 묶음이다
    24: OsmLink("신분당선 연장", "신분당선 연장", "name", osm_kinds=("construction",)),
    25: OsmLink("신분당선 연장", "신분당선 연장", "name", osm_kinds=("proposed",)),
    28: OsmLink("3호선 연장", "송파하남선", "text", phrase="송파하남선"),
    30: OsmLink("8호선 연장", "별내선 연장", "text", phrase="별내선 연장"),
    # OSM 선의 두 끝이 서정리역(283 m)·평택지제역(158 m)이다
    59: OsmLink("수원발 KTX 직결선", "평택고속연결선", "ends"),
}

SPLIT_PLANS: Final[tuple[SplitPlan, ...]] = (
    # 4번: 인천대입구~마석 — OSM 선을 용산역에서 잘라 인천대입구~용산 토막만 쓴다(4번 partial).
    # 용산~상봉은 5번(gtx-b-2) 이 쓰고, 상봉~마석 토막은 어느 구간에도 주지 않는다(None).
    SplitPlan("GTX-B", start="인천대입구역", cuts=("용산역", "상봉역"), rows=(4, 5, None)),
    # 20·21번: 1단계 석남역~청라국제업무단지, 2단계 청라국제업무단지~청라국제도시역
    SplitPlan("7호선 연장", start="석남역", cuts=("청라국제업무단지역",), rows=(20, 21)),
)

DEFAULT_CONFIG: Final[BuildConfig] = BuildConfig(slugs=SLUGS, links=OSM_LINKS, plans=SPLIT_PLANS)

_NOTE: Final[str] = (
    "구간 값은 research/verify-part-*.json 에서 verified=true 인 행을 그대로 옮긴 것이다. "
    "등급은 stage 에서 계산한다. 선형(geometry_kind·osm_name)과 nearby_stations 는 "
    "pipeline.build_lines 가 채운다. nearby_stations 는 구간 선형 가까이에 있는 운영 역 후보이며 "
    "확정된 환승역이 아니다."
)


def _norm(text: str) -> str:
    # 공백을 모두 지운다
    return _WS_RE.sub("", text)


def _check_as_of(as_of: str) -> str:
    try:
        parsed = datetime.date.fromisoformat(as_of)
    except ValueError as exc:
        raise ValueError(f"기준일은 YYYY-MM-DD 여야 한다: {as_of!r}") from exc
    if parsed.isoformat() != as_of:
        raise ValueError(f"기준일은 YYYY-MM-DD 여야 한다: {as_of!r}")
    return as_of


def load_rows(research_dir: Path) -> list[dict[str, Any]]:
    """research/verify-part-*.json 을 모두 읽어 행 번호 순으로 합친다.

    Args:
        research_dir: research 디렉토리.

    Returns:
        대조 행, row 오름차순.

    Raises:
        ValueError: 파일이 없거나 내용이 행의 배열이 아닐 때.
    """
    paths = sorted(research_dir.glob("verify-part-*.json"))
    if not paths:
        raise ValueError(f"대조 파일이 없다: {research_dir}/verify-part-*.json")
    rows: list[dict[str, Any]] = []
    for path in paths:
        with path.open(encoding="utf-8") as f:
            part = json.load(f)
        if not isinstance(part, list) or not all(isinstance(r, dict) for r in part):
            raise ValueError(f"대조 파일은 행(객체)의 배열이어야 한다: {path}")
        rows += part
    if not all(isinstance(r.get("row"), int) for r in rows):
        raise ValueError("대조 행에 정수 row 가 있어야 한다")
    return sorted(rows, key=lambda r: int(r["row"]))


def _assign_ids(
    rows: Sequence[Mapping[str, Any]], slugs: Mapping[str, str]
) -> dict[int, tuple[str, str]]:
    """행 번호 → (노선 id, 구간 id). 미확인 행도 번호를 차지한다(id 가 밀리지 않게)."""
    if [r["row"] for r in rows] != list(range(len(rows))):
        raise ValueError("대조 행 번호는 0부터 빠짐없이 이어져야 한다")
    counts: Counter[str] = Counter()
    ids: dict[int, tuple[str, str]] = {}
    for r in rows:
        name = r["line"]
        if name not in slugs:
            raise ValueError(f"{r['row']}번 행: 슬러그 표에 없는 노선 이름 {name!r}")
        counts[name] += 1
        ids[r["row"]] = (slugs[name], f"{slugs[name]}-{counts[name]}")
    return ids


def _unverified_md(
    rows: Sequence[Mapping[str, Any]], ids: Mapping[int, tuple[str, str]], as_of: str
) -> str:
    """verified 가 true 가 아닌 행을 마크다운 목록으로 만든다 (값은 대조 기록 그대로)."""
    unverified = [r for r in rows if r["verified"] is not True]
    md = [
        f"# 대조에서 확인하지 못한 구간 ({as_of})",
        "",
        "`research/verify-part-*.json` 에서 `verified=false` 인 행이다. "
        "`data/lines.json` 에는 넣지 않았다.",
        "아래 값은 대조 기록을 그대로 옮긴 것이고, 고치거나 채우지 않았다.",
        "",
        f"- 전체 행: {len(rows)}",
        f"- 확인된 행(lines.json 에 실음): {len(rows) - len(unverified)}",
        f"- 확인하지 못한 행: {len(unverified)}",
        "",
    ]
    for r in unverified:
        target = r["target_open"] if r["target_open"] is not None else "없음(null)"
        md += [
            f"## {r['row']}번 — {r['line']} {r['from']}~{r['to']}",
            "",
            f"- 예약한 구간 id: `{ids[r['row']][1]}` (확인되면 이 id 로 싣는다)",
            f"- 종류: {r['kind']}",
            f"- 단서의 단계: {r['stage']} (확인된 값 아님)",
            f"- 개통 목표: {target}",
            f"- 기준일: {r['as_of']}",
            f"- 이유(단계 근거 칸): {r['stage_basis']}",
            f"- 단서와 달라진 점: {r['changed']}",
            f"- 메모: {r['note']}",
            "- 연 출처:",
        ]
        md += [f"  - [{s['title']}]({s['url']})" for s in r["sources"]]
        md.append("")
    return "\n".join(md)


def _osm_lines(osm: Mapping[str, Any], link: OsmLink) -> MultiLine | None:
    """대응표가 가리키는 OSM 묶음의 선을 파일 순서대로 모은다. 그 이름이 없으면 None."""
    lines: MultiLine = []
    found = False
    for feature in osm.get("features", []):
        properties = feature["properties"]
        if properties["name"] != link.osm_name:
            continue
        if link.osm_kinds and properties["osm_kind"] not in link.osm_kinds:
            continue
        found = True
        for line in feature["geometry"]["coordinates"]:
            lines.append([(float(lat), float(lon)) for lon, lat in line])
    return lines if found else None


def _dist_to_lines_m(point: LatLon, lines: Sequence[Sequence[LatLon]]) -> float:
    best = float("inf")
    for line in lines:
        for i in range(len(line) - 1):
            best = min(best, point_segment_dist_m(point, line[i], line[i + 1]))
    return best


class _StationIndex:
    """역 이름(정규화) → 좌표들."""

    def __init__(self, stations: Sequence[Station]) -> None:
        self._by_name: dict[str, list[LatLon]] = {}
        for station in stations:
            key = normalize_station_name(station.name)
            if key:
                self._by_name.setdefault(key, []).append(station.at)

    def nearest(self, name: str, lines: Sequence[Sequence[LatLon]]) -> tuple[LatLon, float] | None:
        """그 이름의 역 가운데 선형에 가장 가까운 것의 (좌표, 거리 m). 없으면 None."""
        best: tuple[LatLon, float] | None = None
        for at in self._by_name.get(normalize_station_name(name), []):
            d = _dist_to_lines_m(at, lines)
            if best is None or d < best[1]:
                best = (at, d)
        return best


def _station_tokens(text: str) -> list[str]:
    """시점·종점 글에서 역 이름만 고른다 — 가운뎃점으로 가르고 "역"으로 끝나는 것만.

    "양주 고읍지구"·"한양대(안산)" 같은 지명은 역 좌표로 찾지 않는다
    (같은 이름의 다른 역을 집을 수 있다).
    """
    tokens = [part.strip() for part in text.split(_NAME_SEPARATOR)]
    return [t for t in tokens if t.endswith(_STATION_SUFFIX) and len(t) > len(_STATION_SUFFIX)]


def _row_text(row: Mapping[str, Any]) -> str:
    parts = [row["stage_basis"], row["note"], row["changed"], *(s["title"] for s in row["sources"])]
    return _norm(" ".join(parts))


def _check_link(row: Mapping[str, Any], link: OsmLink, lines: MultiLine | None) -> None:
    """대응표 한 줄의 근거를 확인한다 (ends 는 선형이 필요해 따로 본다)."""
    n = row["row"]
    if row["line"] != link.line:
        raise ValueError(
            f"{n}번 행: 대응표의 노선 이름 {link.line!r} 이 행의 {row['line']!r} 과 다르다 "
            "(행 번호가 밀렸는지 확인)"
        )
    if link.evidence == "name" and _norm(row["line"]) != _norm(link.osm_name):
        raise ValueError(f"{n}번 행: 노선 이름이 OSM 이름 {link.osm_name!r} 과 같지 않다")
    if link.evidence == "text" and (not link.phrase or _norm(link.phrase) not in _row_text(row)):
        raise ValueError(f"{n}번 행: 대조 글에 {link.phrase or link.osm_name!r} 이 없다")
    if lines is None:
        raise ValueError(f"{n}번 행: OSM 선형 파일에 {link.osm_name!r} 묶음이 없다")


@dataclass(slots=True)
class _Geometry:
    """구간 하나의 선형 판정 (none·point 는 여기 두지 않는다)."""

    kind: Literal["osm", "osm-partial", "osm-line", "approx"]
    lines: MultiLine
    group: tuple[str, tuple[str, ...]]


def _try_split(
    plan: SplitPlan, lines: MultiLine, index: _StationIndex
) -> tuple[dict[int, MultiLine] | None, str]:
    """계획대로 잘라 행 번호 → 선형을 만든다. 못 자르면 (None, 이유)."""
    if len(lines) != 1:
        return None, f"한 방향 선이 {len(lines)}개라 경로 순서를 정할 수 없다"
    path = lines[0]
    start = index.nearest(plan.start, lines)
    if start is not None and _dist_to_lines_m(start[0], [path[:2]]) > _dist_to_lines_m(
        start[0], [path[-2:]]
    ):
        path = path[::-1]
    cuts: list[LatLon] = []
    for name in plan.cuts:
        found = index.nearest(name, [path])
        if found is None:
            return None, f"경계 역 {name!r} 의 좌표를 찾지 못했다"
        if found[1] > BOUNDARY_TOL_M:
            return None, f"경계 역 {name!r} 이 선형에서 {found[1]:.0f} m 떨어져 있다"
        cuts.append(found[0])
    pieces = split_at([path], cuts, BOUNDARY_TOL_M)
    by_row: dict[int, MultiLine] = {}
    for row, piece in zip(plan.rows, pieces, strict=True):
        if row is not None:
            by_row.setdefault(row, []).extend(piece)
    if any(not piece for piece in by_row.values()):
        return None, "자른 조각 가운데 빈 것이 있다"
    return by_row, ""


def _nearby(lines: MultiLine, operating: Sequence[Station]) -> list[dict[str, Any]]:
    """선형에서 NEARBY_M 안의 운영 역을 경로 순서로, 같은 이름은 하나로 묶어 돌려준다."""
    grouped: dict[str, tuple[str, set[str]]] = {}
    for station in stations_near_line(lines, operating, NEARBY_M):
        key = normalize_station_name(station.name)
        if key not in grouped:
            grouped[key] = (key, set())
        grouped[key][1].update(station.lines)
    return [{"station": name, "lines": sorted(names)} for name, names in grouped.values() if names]


def _nearby_at_vertices(
    lines: MultiLine, operating: Sequence[Station]
) -> list[dict[str, Any]]:
    """개략 선(approx)의 꼭짓점(경유지) NEARBY_M 안의 운영 역만 본다.

    두 경유지 사이 직선이 우연히 지나가는 역은 경유역이 아니므로 뺀다.
    순서는 꼭짓점 순서, 같은 역은 한 번만 낸다.
    """
    grouped: dict[str, set[str]] = {}
    for line in lines:
        for vertex in line:
            for station in operating:
                if dist_m(vertex, station.at) <= NEARBY_M:
                    key = normalize_station_name(station.name)
                    grouped.setdefault(key, set()).update(station.lines)
    return [{"station": name, "lines": sorted(names)} for name, names in grouped.items() if names]


def _mark_undecided(
    nearby: list[dict[str, Any]], stops: Sequence[Mapping[str, Any]], where: str
) -> None:
    """수립안 노선도에 이름만 있고 역 위치가 정해지지 않은 경유지에 「위치 미정」을 붙인다.

    개략 선은 그 경유지를 가까운 운영 역 좌표로 임시로 지나가게 그렸다. 그 운영 역 항목에
    position="undecided" 와 노선도에 적힌 이름(plan_name)을 단다. 새 위치 사실은 넣지 않는다.

    Raises:
        ValueError: 적은 운영 역이 nearby_stations 에 없을 때(경유 좌표가 바뀌었는지 확인해야 한다).
    """
    for stop in stops:
        target = normalize_station_name(str(stop["near_station"]))
        hit = next((item for item in nearby if item["station"] == target), None)
        if hit is None:
            raise ValueError(
                f"{where}: 위치 미정 경유지의 운영 역 {stop['near_station']!r} 이 가까운 역에 없다"
            )
        hit["position"] = "undecided"
        hit["plan_name"] = str(stop["plan_name"])


def _is_single_station(row: Mapping[str, Any]) -> bool:
    """시점과 종점이 같은 역 하나인지 본다 — "…역"으로 적힌 한 이름일 때만."""
    tokens = _station_tokens(row["from"])
    return len(tokens) == 1 and _norm(tokens[0]) == _norm(row["from"]) == _norm(row["to"])


def _point_of(name: str, groups: Sequence[Sequence[Station]]) -> LatLon | None:
    """역 이름의 좌표 하나를 찾는다.

    묶음을 앞에서부터 보고 이름이 처음 나온 묶음에서 고른다. 같은 이름이 NEARBY_M 안에
    모여 있으면 첫 좌표, 멀리 떨어져 여럿이면 어느 것인지 가릴 수 없어 None.
    """
    key = normalize_station_name(name)
    for group in groups:
        hits = [s.at for s in group if normalize_station_name(s.name) == key]
        if hits:
            first = hits[0]
            return first if all(dist_m(first, h) <= NEARBY_M for h in hits) else None
    return None


def _drop_straight(lines: Sequence[Sequence[LatLon]]) -> tuple[MultiLine, list[float]]:
    """점 2개짜리 긴 직선을 뺀다 — 실제 선형이 아니라 표시일 뿐이다.

    Returns:
        남긴 선, 뺀 직선의 길이(km) 목록.
    """
    kept: MultiLine = []
    dropped: list[float] = []
    for line in lines:
        if len(line) == 2 and length_m([line]) > LONG_STRAIGHT_M:
            dropped.append(length_m([line]) / 1000)
        else:
            kept.append(list(line))
    return kept, dropped


def build(inputs: BuildInputs, config: BuildConfig = DEFAULT_CONFIG) -> BuildResult:
    """대조 행에서 lines.json·sections.geojson·미확인 목록을 만든다 (파일을 쓰지 않는다).

    선형 규칙:
      - 대응표(config.links)에 없는 행: 시점과 종점이 같은 역 하나면 point — 역 좌표 한 점
        (_point_of). 좌표를 못 찾으면 none. 그 밖의 행은 none.
      - OSM 선이 점 2개짜리 긴 직선(LONG_STRAIGHT_M 넘음)이면 실제 선형이 아니라 뺀다.
        다 빼고 남은 선이 없으면 none.
      - 한 OSM 묶음을 구간 하나가 쓰면 그 선 전체(한 방향)가 구간 선형 — osm.
      - 여럿이 쓰면 계획(config.plans)의 경계 역에서 자른다 — osm. 경계 역 좌표를 못 찾거나
        선에서 BOUNDARY_TOL_M 넘게 떨어져 있으면 자르지 않고 노선 선형을 함께 쓴다 — osm-line.
      - 구간의 시·종점 역이 선형에서 END_COVER_M 넘게 떨어져 있으면 그 OSM 선은 구간을
        덮지 않는다 — none. 대응표가 partial 이면 덮은 만큼만 그린다 — osm-partial.

    Args:
        inputs: 대조 행·OSM 선형·역·영상·기준일.
        config: 슬러그 표와 OSM 대응표.

    Returns:
        lines.json 내용, sections.geojson 내용, 미확인 목록, 보고 줄.

    Raises:
        ValueError: 행 번호가 이어지지 않을 때, 슬러그 표에 없는 노선, 영상 파일의 모르는 노선 id,
            대응표의 근거가 확인되지 않을 때.
    """
    _check_as_of(inputs.as_of)
    rows = sorted(inputs.rows, key=lambda r: int(r["row"]))
    ids = _assign_ids(rows, config.slugs)
    verified = [r for r in rows if r["verified"] is True]
    by_row = {int(r["row"]): r for r in verified}
    index = _StationIndex(inputs.stations)
    report: list[str] = []

    # 0) 역 하나짜리 구간(대응표 없음) — 역 좌표 한 점. 못 찾으면 None
    point_rows: dict[int, LatLon | None] = {}
    for n, row in by_row.items():
        if n in config.links or not _is_single_station(row):
            continue
        at = _point_of(row["from"], inputs.point_stations)
        point_rows[n] = at
        if at is None:
            report.append(
                f"none      {ids[n][1]}: 역 {row['from']!r} 의 좌표를 한 곳으로 가리지 못했다"
            )
        else:
            report.append(f"point     {ids[n][1]}: 역 {row['from']} 한 점 {at[0]:.5f}, {at[1]:.5f}")

    # 1) 대응표 확인 + OSM 묶음별로 행 모으기
    group_rows: dict[tuple[str, tuple[str, ...]], list[int]] = {}
    group_lines: dict[tuple[str, tuple[str, ...]], MultiLine] = {}
    group_dropped: dict[tuple[str, tuple[str, ...]], list[float]] = {}
    for n, row in by_row.items():
        link = config.links.get(n)
        if link is None:
            continue
        raw = _osm_lines(inputs.osm, link)
        _check_link(row, link, raw)
        key = (link.osm_name, link.osm_kinds)
        if key not in group_lines:
            kept, dropped = _drop_straight(raw or [])
            group_lines[key] = one_direction(kept, PAIR_TOL_M)
            group_dropped[key] = dropped
        group_rows.setdefault(key, []).append(n)

    # 2) 묶음마다 구간 선형 정하기
    geometry: dict[int, _Geometry] = {}
    for key, members in group_rows.items():
        lines = group_lines[key]
        names = ", ".join(ids[n][1] for n in members)
        for km in group_dropped[key]:
            report.append(
                f"제외      {names}: OSM {key[0]!r} 의 점 2개짜리 직선({km:.1f} km)은 "
                "실제 선형이 아니라 뺐다"
            )
        if not lines:
            for n in members:
                report.append(
                    f"none      {ids[n][1]}: OSM {key[0]!r} 에 실제 선형이 없다 (점 2개짜리 직선뿐)"
                )
            continue
        if len(members) == 1:
            geometry[members[0]] = _Geometry("osm", lines, key)
            continue
        plan = next(
            (
                p
                for p in config.plans
                if p.osm_name == key[0] and {r for r in p.rows if r is not None} == set(members)
            ),
            None,
        )
        split, reason = (
            _try_split(plan, lines, index) if plan else (None, "자르는 계획(경계 역)이 없다")
        )
        if split is None:
            report.append(f"osm-line  {names}: OSM {key[0]!r} 을 구간으로 자르지 못했다 — {reason}")
            for n in members:
                geometry[n] = _Geometry("osm-line", lines, key)
        else:
            for n in members:
                geometry[n] = _Geometry("osm", split[n], key)

    # 2b) 대응표가 없는 행의 개략 선형(approx) — 다리마다 경유 좌표를 준 순서대로 직선으로 잇는다
    for n, row in by_row.items():
        if n in config.links or "approx" not in row:
            continue
        bridges: MultiLine = [approx_line(bridge) for bridge in row["approx"]]
        geometry[n] = _Geometry("approx", bridges, ("", ()))

    def kind_of(n: int) -> str:
        return geometry[n].kind if n in geometry else "none"

    # 3) OSM 선이 구간을 실제로 덮는지 — 시·종점 역이 선 가까이에 있는지
    for n, geo in list(geometry.items()):
        if geo.kind == "approx":
            report.append(f"approx    {ids[n][1]}: 개략 선형 {len(geo.lines)}개 다리 (OSM 에 없음)")
            continue
        row = by_row[n]
        link = config.links[n]
        section_id = ids[n][1]
        checked: list[str] = []
        unresolved: list[str] = []
        far: list[str] = []
        for end in ("from", "to"):
            tokens = _station_tokens(row[end])
            if not tokens:
                unresolved.append(row[end])
            for token in tokens:
                found = index.nearest(token, geo.lines)
                if found is None:
                    unresolved.append(token)
                    continue
                checked.append(f"{token} {found[1]:.0f} m")
                if found[1] > END_COVER_M:
                    far.append(f"{token} {found[1]:.0f} m")
        if link.evidence == "ends":
            ends_ok = all(_station_tokens(row[end]) for end in ("from", "to")) and not unresolved
            for end in ("from", "to"):
                for token in _station_tokens(row[end]):
                    found = index.nearest(token, group_lines[geo.group])
                    ends_ok = ends_ok and found is not None and found[1] <= ENDS_EVIDENCE_M
            if not ends_ok:
                raise ValueError(
                    f"{n}번 행: 시·종점 역이 모두 OSM {link.osm_name!r} 선에서 "
                    f"{ENDS_EVIDENCE_M:.0f} m 안이어야 잇는다 ({row['from']}~{row['to']})"
                )
        if far and not (link.partial and geo.kind == "osm"):
            report.append(
                f"none      {section_id}: OSM {link.osm_name!r} 이 구간"
                f"({row['from']}~{row['to']})을 덮지 않는다 — {', '.join(far)} "
                f"(허용 {END_COVER_M:.0f} m)"
            )
            del geometry[n]
            continue
        if link.partial and geo.kind == "osm" and (far or unresolved):
            detail = f"떨어진 역: {', '.join(far) or '없음'}"
            if unresolved:
                detail += f" · 좌표로 확인하지 못한 시·종점: {', '.join(unresolved)}"
            report.append(
                f"osm-partial {section_id}: OSM {link.osm_name!r} 은 구간"
                f"({row['from']}~{row['to']})의 일부만 덮는다 — {detail}"
            )
            geo.kind = "osm-partial"
            continue
        detail = f"확인한 역: {', '.join(checked) or '없음'}"
        if unresolved:
            detail += f" · 좌표로 확인하지 못한 시·종점: {', '.join(unresolved)}"
        if geo.kind == "osm":
            report.append(f"osm       {section_id}: OSM {link.osm_name!r} — {detail}")
        else:
            report.append(f"osm-line  {section_id}: OSM {link.osm_name!r} (노선 공유) — {detail}")

    # 4) lines.json
    for line_id in inputs.videos:
        if line_id not in {ids[int(r["row"])][0] for r in verified}:
            raise ValueError(f"영상 파일의 노선 id {line_id!r} 가 lines.json 에 없다")
    lines_out: dict[str, dict[str, Any]] = {}
    for row in verified:
        n = int(row["row"])
        line_id, section_id = ids[n]
        line = lines_out.setdefault(
            line_id,
            {
                "id": line_id,
                "name": row["line"],
                # 제목에 공정률 숫자가 든 영상은 싣지 않는다 (데이터 원칙: 공정률 숫자 금지)
                "videos": [
                    dict(v)
                    for v in inputs.videos.get(line_id, [])
                    if not lines_schema.has_progress_figure(str(v.get("title", "")))
                ],
                "sections": [],
            },
        )
        section: dict[str, Any] = {
            "id": section_id,
            "from": row["from"],
            "to": row["to"],
            "kind": row["kind"],
            "stage": row["stage"],
            "target_open": row["target_open"],
            "sources": [{"title": s["title"], "url": s["url"]} for s in row["sources"]],
            "as_of": row["as_of"],
        }
        if "plan_status" in row:
            section["plan_status"] = row["plan_status"]
        kind = kind_of(n)
        if kind == "none" and point_rows.get(n) is not None:
            kind = "point"
        geo_or_none = geometry.get(n)
        section["geometry_kind"] = kind
        if geo_or_none is not None and kind in ("osm", "osm-partial", "osm-line"):
            section["osm_name"] = geo_or_none.group[0]
        if geo_or_none is not None and kind == "approx":
            section["nearby_stations"] = _nearby_at_vertices(geo_or_none.lines, inputs.operating)
        else:
            section["nearby_stations"] = (
                _nearby(geo_or_none.lines, inputs.operating)
                if geo_or_none is not None and kind in ("osm", "osm-partial")
                else []
            )
        if row.get("undecided_stops"):
            _mark_undecided(section["nearby_stations"], row["undecided_stops"], section_id)
        section["research_row"] = n
        line["sections"].append(section)
    doc: dict[str, Any] = {"as_of": inputs.as_of, "note": _NOTE, "lines": list(lines_out.values())}

    # 5) sections.geojson — osm·osm-partial 은 구간마다, osm-line 은 묶음마다, point 는 구간마다
    features: list[tuple[str, dict[str, Any]]] = []
    for n, geo in geometry.items():
        if geo.kind in ("osm", "osm-partial", "approx"):
            line_id, section_id = ids[n]
            properties = {"line_id": line_id, "section_id": section_id, "geometry_kind": geo.kind}
            features.append((section_id, multiline_feature(geo.lines, properties)))
    for n, at in point_rows.items():
        if at is not None:
            line_id, section_id = ids[n]
            point_properties = {
                "line_id": line_id,
                "section_id": section_id,
                "geometry_kind": "point",
            }
            features.append((section_id, point_feature(at, point_properties)))
    for key, members in group_rows.items():
        shared = sorted(ids[n][1] for n in members if kind_of(n) == "osm-line")
        if not shared:
            continue
        line_ids = {ids[n][0] for n in members if kind_of(n) == "osm-line"}
        if len(line_ids) != 1:
            raise ValueError(f"OSM {key[0]!r} 을 함께 쓰는 구간이 한 노선이 아니다: {shared}")
        shared_properties: dict[str, Any] = {
            "line_id": next(iter(line_ids)),
            "section_id": None,
            "section_ids": shared,
            "geometry_kind": "osm-line",
        }
        features.append((shared[0], multiline_feature(group_lines[key], shared_properties)))
    features.sort(key=lambda item: item[0])
    empty = [key for key, feature in features if not feature["geometry"]["coordinates"]]
    if empty:
        raise ValueError(f"선형이 비어 있는 구간이 있다: {empty}")
    sections = feature_collection([feature for _, feature in features])

    used = {
        key[0] for key, members in group_rows.items() if any(kind_of(n) != "none" for n in members)
    }
    all_names = sorted({f["properties"]["name"] for f in inputs.osm.get("features", [])})
    unused = [name for name in all_names if name not in used]
    if unused:
        report.append("어느 구간에도 쓰지 않은 OSM 묶음: " + ", ".join(unused))
    return BuildResult(doc, sections, _unverified_md(rows, ids, inputs.as_of), report)


def _stations_from_json(data: object, groups: Sequence[str] = ("existing", "new")) -> list[Station]:
    """stations.json({"existing": [...], "new": [...]})에서 고른 묶음을 Station 목록으로 읽는다."""
    if not isinstance(data, dict):
        raise ValueError("stations.json 의 최상위가 객체가 아니다")
    stations: list[Station] = []
    for group in groups:
        for item in data.get(group, []):
            stations.append(Station(str(item["name"]), float(item["lat"]), float(item["lon"])))
    return stations


def _load_videos(path: Path) -> dict[str, list[dict[str, Any]]]:
    """노선별 영상 파일을 읽는다. 없으면 빈 dict."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or not all(isinstance(v, list) for v in data.values()):
        raise ValueError(f"영상 파일은 {{노선 id: [영상]}} 모양이어야 한다: {path}")
    return {str(k): list(v) for k, v in data.items()}


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="pipeline.build_lines",
        description="대조 결과를 data/lines.json 과 구간 선형으로 병합한다.",
    )
    parser.add_argument("--as-of", required=True, help="기준일 YYYY-MM-DD")
    parser.add_argument("--root", type=Path, default=Path("."), help="프로젝트 루트(입력 위치)")
    parser.add_argument("--out-root", type=Path, help="산출물을 쓸 루트 (기본: --root)")
    parser.add_argument(
        "--youtube-date",
        help="읽을 영상 파일의 기준일 research/youtube-<날짜>.json (기본: --as-of)",
    )
    parser.add_argument(
        "--stations-csv",
        type=Path,
        default=Path(DEFAULT_STATIONS_CSV),
        help="운영 역 CSV (상대 경로는 --root 기준, 읽기만 한다)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """명령줄 진입점.

    검증(lines_schema)을 통과한 뒤에만 파일을 쓴다.

    Args:
        argv: 인자 목록. None 이면 sys.argv.

    Returns:
        종료 코드. 0 은 성공, 1 은 입력을 읽지 못했거나 내용·검증이 틀렸을 때.
    """
    args = _parse_args(argv)
    root: Path = args.root
    out_root: Path = args.out_root if args.out_root is not None else root
    csv_path: Path = (
        args.stations_csv if args.stations_csv.is_absolute() else root / args.stations_csv
    )
    try:
        as_of = _check_as_of(args.as_of)
        with (root / "public/data/new_osm.geojson").open(encoding="utf-8") as f:
            osm = json.load(f)
        with (root / "public/data/stations.json").open(encoding="utf-8") as f:
            stations_json = json.load(f)
        osm_stations = _stations_from_json(stations_json)
        operating = load_existing_stations(csv_path)
        result = build(
            BuildInputs(
                rows=load_rows(root / "research"),
                osm=osm,
                stations=[*osm_stations, *operating],
                operating=operating,
                videos=_load_videos(
                    root / "research" / f"youtube-{args.youtube_date or as_of}.json"
                ),
                as_of=as_of,
                # 역 하나짜리 구간은 신규 역을 먼저 찾는다 (같은 이름이 떨어져 있을 때)
                point_stations=(
                    _stations_from_json(stations_json, ("new",)),
                    _stations_from_json(stations_json, ("existing",)),
                    operating,
                ),
            )
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"실패: {exc!r}" if isinstance(exc, KeyError) else f"실패: {exc}", file=sys.stderr)
        return 1

    errors = lines_schema.validate(result.doc)
    errors += lines_schema.validate_osm_names(result.doc, lines_schema.osm_names_of(osm))
    errors += lines_schema.validate_section_features(result.doc, result.sections)
    if errors:
        for message in errors:
            print(message, file=sys.stderr)
        print(f"실패: 검증 오류 {len(errors)}개 — 파일을 쓰지 않았다", file=sys.stderr)
        return 1

    lines_text = json.dumps(result.doc, ensure_ascii=False, indent=2) + "\n"
    outputs = {
        "data/lines.json": lines_text,
        "public/data/lines.json": lines_text,
        "public/data/sections.geojson": dumps_stable(result.sections),
        f"research/unverified-{as_of}.md": result.unverified_md,
    }
    for name, text in outputs.items():
        write_text_stable(out_root / name, text)
        print(f"{out_root / name}: {len(text.encode('utf-8')):,} bytes")
    for line in lines_schema.summarize(result.doc):
        print(line)
    for line in result.report:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
