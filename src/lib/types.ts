/**
 * 공유 계약 — public/data/* 의 모양과 화면이 함께 쓰는 타입.
 *
 * 데이터 파일을 실제로 열어 확인한 구조다(2026-11-28, 노선 57 · 구간 73).
 * 이 파일은 공유 파일이다 — 레인 혼자 고치지 않는다 (docs/WEB_CONTRACT.md §6).
 */

/** 단계 1~7 (SPEC §1.1). */
export type Stage = 1 | 2 | 3 | 4 | 5 | 6 | 7;

/** 등급: 1 공사 중 · 2 확정 계획 · 3 구상. 단계에서 계산한다(`tierOf`). */
export type Tier = 1 | 2 | 3;

/** `tierOf` 의 결과. 7단계(개통)는 등급이 없다. */
export type TierOrOpen = Tier | "open";

/**
 * 구간 선형의 종류.
 * - osm: 구간 선형이 있다 (sections.geojson 에 feature 하나)
 * - osm-partial: 선형이 구간의 일부만 있다 — 그 선은 그대로 그리고 "선형 일부만 있습니다"라고 밝힌다
 * - osm-line: 노선 선형만 있고 구간으로 자르지 못했다 (여러 구간이 feature 하나를 같이 쓴다)
 * - point: 역 하나짜리 구간 — 선 대신 역 표식(점) 하나로 그린다
 * - approx: 개략 선형 (지금 데이터에는 없다)
 * - none: 선형 없음 — 지도에 그리지 않고 목록·일정 표에만 싣는다
 */
export type GeometryKind = "osm" | "osm-partial" | "osm-line" | "point" | "approx" | "none";

/** 출처 링크. 구간마다 하나 이상 있다 (SPEC N2). */
export interface Source {
  title: string;
  url: string;
}

/** 관련 영상 링크 (F11). 지금 데이터는 전부 빈 배열이다. */
export interface Video {
  title: string;
  channel: string;
  url: string;
  published: string;
}

/**
 * 구간 선형에서 150 m 안에 있는 운영 역 후보.
 * 확정된 환승역이 아니다 — 지나가기만 하는 역도 들어 있다.
 * `lines` 는 운영 역 CSV 표기 그대로다("경부선", "9호선2~3단계" 등).
 * 화면의 기존 노선 이름으로 바꾸려면 `existingLineNameOf` 를 쓴다.
 */
export interface NearbyStation {
  station: string;
  lines: string[];
  /**
   * 수립안 노선도에 이름만 있고 역 위치가 정해지지 않은 경유지(청라 등). 개략 선은 이 운영 역 좌표를
   * 임시로 지난다. 확정 고시본 대조(T8-11) 때 실제 위치로 바꾸거나 지운다.
   */
  position?: "undecided";
  /** 노선도에 적힌 이름 (position 이 있을 때만). */
  plan_name?: string;
}

/** 구간 — 데이터와 화면의 기본 단위 (SPEC §1.2). */
export interface Section {
  id: string;
  from: string;
  to: string;
  /** 종류: GTX · 광역철도 · 일반철도 · 도시철도 · 경전철 · 트램 */
  kind: string;
  stage: Stage;
  /** 개통 목표 "YYYY" 또는 "YYYY-MM". 공식 자료에 없으면 null(미정). */
  target_open: string | null;
  sources: Source[];
  /** 기준일 "YYYY-MM-DD" 또는 "YYYY-MM". */
  as_of: string;
  geometry_kind: GeometryKind;
  /** OSM 묶음 이름. 선형이 없는 구간(none)에는 키 자체가 없다. */
  osm_name?: string;
  nearby_stations: NearbyStation[];
  /** 확정 환승역 (SPEC §5). 지금 데이터에는 이 키가 없다. */
  transfers?: string[];
  /** 대조 행 번호 — 화면에 쓰지 않는다. */
  research_row: number;
  /** 고시 전 계획안(수립안)에서 온 구간이면 "draft" (SPEC §1.3). 확정된 구간에는 키가 없다. */
  plan_status?: "draft";
}

/** 신규 노선. */
export interface Line {
  id: string;
  name: string;
  videos: Video[];
  sections: Section[];
}

/** public/data/lines.json */
export interface LinesDoc {
  as_of: string;
  note: string;
  lines: Line[];
}

/** 노선 정보를 붙여 펼친 구간. 목록·지도·일정 표가 함께 쓴다. */
export interface FlatSection {
  lineId: string;
  lineName: string;
  section: Section;
  tier: TierOrOpen;
  /** 지금 띄운 변경 묶음에서 이 구간이 받은 표식 (F19). 없으면 null 또는 키 없음. */
  change?: ChangeMark | null;
}

/** GeoJSON 좌표 — [경도, 위도] 순서다. Leaflet 은 [위도, 경도] 이므로 뒤집어 써야 한다. */
export type LonLat = [number, number];

export interface MultiLineStringGeometry {
  type: "MultiLineString";
  coordinates: LonLat[][];
}

export interface Feature<P> {
  type: "Feature";
  geometry: MultiLineStringGeometry;
  properties: P;
}

export interface FeatureCollection<P> {
  type: "FeatureCollection";
  features: Feature<P>[];
}

/** sections.geojson — 구간 하나에 선형 하나 (osm·osm-partial·approx). */
export interface OsmSectionProps {
  geometry_kind: "osm" | "osm-partial" | "approx";
  line_id: string;
  section_id: string;
}

/** sections.geojson — 역 하나짜리 구간의 표식 (점 하나). */
export interface PointSectionProps {
  geometry_kind: "point";
  line_id: string;
  section_id: string;
}

/** sections.geojson — 여러 구간이 노선 선형 하나를 같이 쓴다. */
export interface OsmLineSectionProps {
  geometry_kind: "osm-line";
  line_id: string;
  section_id: null;
  section_ids: string[];
}

export type SectionFeatureProps = OsmSectionProps | OsmLineSectionProps | PointSectionProps;

/** 점 좌표 — [경도, 위도]. */
export interface PointGeometry {
  type: "Point";
  coordinates: LonLat;
}

/** sections.geojson 의 feature 하나. 선형이면 MultiLineString, 역 하나짜리 구간이면 Point. */
export interface SectionFeature {
  type: "Feature";
  geometry: MultiLineStringGeometry | PointGeometry;
  properties: SectionFeatureProps;
}

/** public/data/sections.geojson (feature 23개: osm 16 · osm-partial 4 · osm-line 2 · point 2 — 2026-11-28) */
export interface SectionFeatureCollection {
  type: "FeatureCollection";
  features: SectionFeature[];
}

/** existing.geojson — 운영 노선(line 21개)과 강(river 3개). */
export interface ExistingFeatureProps {
  kind: "line" | "river";
  name: string;
}
export type ExistingFeature = Feature<ExistingFeatureProps>;
/** public/data/existing.geojson */
export type ExistingFeatureCollection = FeatureCollection<ExistingFeatureProps>;

/** 운영 역 (736개). */
export interface ExistingStation {
  name: string;
  lat: number;
  lon: number;
}

/**
 * OSM 의 공사·계획 역 (56개).
 * `osm_kind`·`osm_opening_date` 는 OSM 커뮤니티 표기다 — 공식 단계·개통 목표가 아니므로
 * 등급이나 개통 목표로 화면에 쓰지 않는다.
 */
export interface NewStation {
  name: string;
  lat: number;
  lon: number;
  osm_kind: "construction" | "proposed";
  osm_opening_date: string | null;
}

/** public/data/stations.json */
export interface StationsDoc {
  existing: ExistingStation[];
  new: NewStation[];
}

/** public/data/meta.json */
export interface Meta {
  as_of: string;
  coordinate_precision: number;
  counts: Record<string, number>;
  osm: {
    attribution: string;
    copyright_url: string;
    license: string;
    license_url: string;
    note: string;
    timestamp_osm_base: string;
  };
  simplify_tol_m: Record<string, number>;
}

/** 도식 노선도의 역 (점). `kind: end` 는 구간 끝점, `meet` 는 기존 노선과 만나는 역이다. */
export interface SchematicNode {
  id: string;
  label: string;
  /** 격자 좌표 (격자 한 칸 = `SchematicDoc.grid` 단위). */
  gx: number;
  gy: number;
  kind: "end" | "meet";
  /** 화면의 기존 노선 이름(existing.geojson 의 name). */
  lines: string[];
  /** 수도권 밖 끝점 — 가장자리에 "○○ 방면"으로 붙인다. */
  outside: boolean;
  /** 위치 미정 경유지 노드 (노선도 이름만 있음, 자리는 임시). */
  undecided?: boolean;
}

/** 도식 노선도의 구간 — 역 id 의 나열이다. 한 역짜리면 역 하나만 그린다. */
export interface SchematicSection {
  section_id: string;
  line_id: string;
  path: string[];
}

/** public/data/schematic.json (docs/DESIGN.md §5). */
export interface SchematicDoc {
  grid: number;
  /** [minGx, minGy, maxGx, maxGy] */
  box: [number, number, number, number];
  nodes: SchematicNode[];
  sections: SchematicSection[];
}

/** 최근 소식 한 건 (F16). 매일 자동으로 모은 참고 링크다 — 단계·개통 목표의 근거가 아니다. */
export interface NewsItem {
  title: string;
  url: string;
  publisher: string;
  /** 기사 게시일 "YYYY-MM-DD". */
  published: string;
  /** 모은 날짜 "YYYY-MM-DD". */
  collected: string;
}

/** public/data/news.json — 노선 id 별, 새것이 앞이다. */
export interface NewsDoc {
  updated: string;
  lines: Record<string, NewsItem[]>;
}

/**
 * 변경 항목의 종류 (SPEC F18).
 * new 새로 생김 · scope 범위가 바뀜 · rename 이름이 바뀜 · removed 빠짐 · candidate 추가검토(계획 반영 아님)
 */
export type ChangeKind = "new" | "scope" | "rename" | "removed" | "candidate";

/** 구간에 붙는 표식: new → 「NEW」, changed(scope·rename) → 「바뀜」. */
export type ChangeMark = "new" | "changed";

/** 변경 항목 하나. 구간이 없는 항목(목록에만 싣는 사업)은 line_id·section_id 가 null 이다. */
export interface ChangeItem {
  kind: ChangeKind;
  line_id: string | null;
  section_id: string | null;
  /** 목록에 보이는 이름. */
  label: string;
  /** 이전 모습 한 줄 (없으면 null). */
  before: string | null;
  /** 이후 모습 한 줄 (없으면 null). */
  after: string | null;
  /** 덧붙이는 말 (없으면 null). */
  note: string | null;
}

/** 변경 묶음 — 한 번의 큰 변화(예: 5차 국가철도망 수립안). */
export interface ChangeSet {
  id: string;
  /** 변경일 "YYYY-MM-DD". */
  date: string;
  title: string;
  /** draft: 고시 전 수립안 · final: 확정. */
  status: "draft" | "final";
  sources: Source[];
  items: ChangeItem[];
}

/** public/data/changes.json — 새 묶음이 앞이다. */
export interface ChangesDoc {
  updated: string;
  sets: ChangeSet[];
}

/** 화면에 내려주는 데이터 묶음 — page.tsx 가 빌드 때 읽어 RailApp 에 넘긴다. */
export interface AppData {
  lines: LinesDoc;
  sectionFeatures: SectionFeatureCollection;
  existing: ExistingFeatureCollection;
  stations: StationsDoc;
  meta: Meta;
  schematic: SchematicDoc;
  news: NewsDoc;
  changes: ChangesDoc;
  /** 빌드한 날 "YYYY-MM-DD" — 변경 띠를 내릴지 정할 때 쓴다. */
  buildDate: string;
}
