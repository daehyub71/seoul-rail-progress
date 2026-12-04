/**
 * 테스트용 작은 데이터 — 가상의 노선이다(실제 노선·일정이 아니다).
 * 세 레인의 컴포넌트 테스트가 같이 쓴다. 공유 파일이므로 혼자 고치지 않는다.
 */
import type { AppData, ChangesDoc, Line, NewsDoc, Section, SchematicDoc, Stage } from "./types";

/** 가상 구간을 만든다. 필요한 값만 덮어쓴다. */
export function makeSection(
  id: string,
  stage: Stage,
  targetOpen: string | null,
  extra: Partial<Section> = {},
): Section {
  return {
    id,
    from: `${id} 시점`,
    to: `${id} 종점`,
    kind: "광역철도",
    stage,
    target_open: targetOpen,
    sources: [{ title: `${id} 출처`, url: `https://example.com/${id}` }],
    as_of: "2026-09",
    geometry_kind: "none",
    nearby_stations: [],
    research_row: 0,
    ...extra,
  };
}

export const TEST_LINES: Line[] = [
  {
    id: "garam",
    name: "가람선",
    videos: [
      { title: "가람선 영상", channel: "채널", url: "https://example.com/v1", published: "2026-10-01" },
    ],
    sections: [
      makeSection("garam-1", 5, "2028-12", {
        geometry_kind: "osm",
        osm_name: "가람선",
        nearby_stations: [{ station: "다솔", lines: ["경부선", "2호선"] }],
      }),
      makeSection("garam-2", 3, "2031"),
      makeSection("garam-3", 1, null),
    ],
  },
  {
    id: "naru",
    name: "나루선",
    videos: [],
    sections: [
      makeSection("naru-1", 6, "2027", { geometry_kind: "osm-line", osm_name: "나루선" }),
      makeSection("naru-2", 5, null, { geometry_kind: "osm-line", osm_name: "나루선" }),
    ],
  },
  {
    id: "maru",
    name: "마루선",
    videos: [],
    sections: [makeSection("maru-1", 2, null)],
  },
];

/**
 * 가상의 도식 격자 — 가람선(garam-1·2·3) · 나루선(naru-1·2) · 마루선(maru-1).
 * 격자 좌표: 가 (0,0) · 나 (4,0) · 다 (4,4) · 라 (8,4) · 마 (0,6) · 바 (2,8) · 사 (6,8).
 */
export const TEST_SCHEMATIC: SchematicDoc = {
  grid: 30,
  box: [0, 0, 8, 8],
  nodes: [
    { id: "가", label: "가역", gx: 0, gy: 0, kind: "end", lines: ["1호선"], outside: false },
    { id: "나", label: "나역", gx: 4, gy: 0, kind: "meet", lines: ["2호선"], outside: false },
    { id: "다", label: "다역", gx: 4, gy: 4, kind: "end", lines: ["4호선"], outside: false },
    { id: "라", label: "라역", gx: 8, gy: 4, kind: "end", lines: [], outside: false },
    { id: "마", label: "마역", gx: 0, gy: 6, kind: "end", lines: [], outside: false },
    { id: "바", label: "바역", gx: 2, gy: 8, kind: "end", lines: ["4호선"], outside: false },
    { id: "사", label: "사역", gx: 6, gy: 8, kind: "end", lines: ["3호선"], outside: true },
  ],
  sections: [
    { section_id: "garam-1", line_id: "garam", path: ["가", "나", "다"] },
    { section_id: "garam-2", line_id: "garam", path: ["다", "라"] },
    { section_id: "garam-3", line_id: "garam", path: ["마"] },
    { section_id: "naru-1", line_id: "naru", path: ["나", "사"] },
    { section_id: "naru-2", line_id: "naru", path: ["바", "사"] },
    { section_id: "maru-1", line_id: "maru", path: ["가", "마"] },
  ],
};

/** 가람선 소식 두 건 (가상). 두 번째는 출처 이름이 비어 있다. */
export const TEST_NEWS: NewsDoc = {
  updated: "2026-11-28",
  lines: {
    garam: [
      {
        title: "가람선 착공 소식",
        url: "https://example.com/news/garam-1",
        publisher: "가람뉴스",
        published: "2026-11-27",
        collected: "2026-11-28",
      },
      {
        title: "가람선 노선 변경 검토",
        url: "https://example.com/news/garam-2",
        publisher: "",
        published: "2026-10-03",
        collected: "2026-11-28",
      },
    ],
  },
};

/**
 * 가상의 변경 묶음 — garam-3 은 새로 생김, maru-1 은 범위가 바뀜, 나머지는 구간 없는 항목.
 * TEST_DATA.buildDate(2026-12-10)에서 60일 안이라 띠가 뜬다.
 */
export const TEST_CHANGES: ChangesDoc = {
  updated: "2026-12-04",
  sets: [
    {
      id: "test-plan",
      date: "2026-12-04",
      title: "가상 철도망 수립안 공개",
      status: "draft",
      sources: [{ title: "가상 공청회 자료", url: "https://example.com/plan" }],
      items: [
        { kind: "new", line_id: "garam", section_id: "garam-3", label: "가람선 · 마 연장", before: null, after: "마역까지 연장 (1단계)", note: null },
        { kind: "scope", line_id: "maru", section_id: "maru-1", label: "마루선 · 가 ~ 마", before: "옛 마루선 · 가 ~ 나", after: "마루선 · 가 ~ 마", note: "이름과 범위가 바뀜" },
        { kind: "new", line_id: null, section_id: null, label: "하늘선", before: null, after: null, note: "시점 · 종점은 고시 뒤 확인" },
        { kind: "removed", line_id: null, section_id: null, label: "바다선 연장", before: null, after: null, note: null },
        { kind: "candidate", line_id: null, section_id: null, label: "추가검토 사업 2건", before: null, after: null, note: "구름선 · 노을선" },
      ],
    },
  ],
};

export const TEST_DATA: AppData = {
  news: TEST_NEWS,
  changes: TEST_CHANGES,
  buildDate: "2026-12-10",
  schematic: TEST_SCHEMATIC,
  lines: { as_of: "2026-11-28", note: "테스트", lines: TEST_LINES },
  sectionFeatures: {
    type: "FeatureCollection",
    features: [
      {
        type: "Feature",
        geometry: {
          type: "MultiLineString",
          coordinates: [[[131.0, 37.0], [131.01, 37.0], [131.02, 37.0]]],
        },
        properties: { geometry_kind: "osm", line_id: "garam", section_id: "garam-1" },
      },
      {
        type: "Feature",
        geometry: { type: "MultiLineString", coordinates: [[[131.0, 37.01], [131.02, 37.01]]] },
        properties: {
          geometry_kind: "osm-line",
          line_id: "naru",
          section_id: null,
          section_ids: ["naru-1", "naru-2"],
        },
      },
    ],
  },
  existing: {
    type: "FeatureCollection",
    features: [
      {
        type: "Feature",
        geometry: { type: "MultiLineString", coordinates: [[[131.02, 36.99], [131.02, 37.02]]] },
        properties: { kind: "line", name: "1호선" },
      },
      {
        type: "Feature",
        geometry: { type: "MultiLineString", coordinates: [[[131.0, 36.99], [131.03, 36.99]]] },
        properties: { kind: "line", name: "2호선" },
      },
      {
        type: "Feature",
        geometry: { type: "MultiLineString", coordinates: [[[130.99, 37.005], [131.03, 37.005]]] },
        properties: { kind: "river", name: "한강" },
      },
    ],
  },
  stations: {
    existing: [{ name: "다솔", lat: 37.0, lon: 131.02 }],
    new: [
      { name: "가람", lat: 37.0, lon: 131.0, osm_kind: "construction", osm_opening_date: null },
    ],
  },
  meta: {
    as_of: "2026-11-28",
    coordinate_precision: 5,
    counts: {},
    osm: {
      attribution: "© OpenStreetMap contributors",
      copyright_url: "https://www.openstreetmap.org/copyright",
      license: "ODbL 1.0",
      license_url: "https://opendatacommons.org/licenses/odbl/1-0/",
      note: "테스트",
      timestamp_osm_base: "2026-11-28T02:01:04Z",
    },
    simplify_tol_m: {},
  },
};
