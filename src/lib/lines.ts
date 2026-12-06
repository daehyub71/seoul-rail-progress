/**
 * 노선·구간 순수 로직 — 단계 → 등급, 구간 펼치기, 개통 목표 정렬·필터·표시.
 *
 * 공유 파일이다 — 레인 혼자 고치지 않는다 (docs/WEB_CONTRACT.md §6).
 */
import type {
  ChangeMark,
  FlatSection,
  GeometryKind,
  Line,
  LinesDoc,
  NearbyStation,
  Section,
  SectionFeatureProps,
  Stage,
  TierOrOpen,
} from "./types";

/** 단계 1~7, 순서대로. 7단계 진행 표시(F12)에 쓴다. */
export const STAGES: readonly Stage[] = [1, 2, 3, 4, 5, 6, 7];

/** 단계 이름 (SPEC §1.1). */
export const STAGE_NAMES: Record<Stage, string> = {
  1: "계획 반영",
  2: "예타",
  3: "기본계획 고시",
  4: "설계",
  5: "착공·공사",
  6: "시운전",
  7: "개통",
};

const TIER_NAMES: Record<TierOrOpen, string> = {
  1: "공사 중",
  2: "확정 계획",
  3: "구상",
  open: "개통",
};

const GEOMETRY_KINDS: readonly GeometryKind[] = ["osm", "osm-partial", "osm-line", "point", "approx", "none"];

/** 단계에서 등급을 정한다: 5·6 → 1(공사 중), 3·4 → 2(확정 계획), 1·2 → 3(구상), 7 → 개통. */
export function tierOf(stage: Stage): TierOrOpen {
  if (stage === 7) return "open";
  if (stage >= 5) return 1;
  if (stage >= 3) return 2;
  return 3;
}

/** 등급 이름. */
export function tierName(tier: TierOrOpen): string {
  return TIER_NAMES[tier];
}

/** 단계 이름. */
export function stageName(stage: Stage): string {
  return STAGE_NAMES[stage];
}

/** 노선 → 구간으로 펼친다. 노선 순서와 노선 안의 구간 순서를 지킨다. */
export function flattenSections(
  lines: readonly Line[],
  marks: ReadonlyMap<string, ChangeMark> = new Map(),
): FlatSection[] {
  return lines.flatMap((line) =>
    line.sections.map((section) => ({
      lineId: line.id,
      lineName: line.name,
      section,
      tier: tierOf(section.stage),
      change: marks.get(section.id) ?? null,
    })),
  );
}

/**
 * 처음에 골라 둘 노선. 바라는 노선이 있으면 그 노선, 없으면 공사 중(①) 구간이 있는 첫 노선,
 * 그것도 없으면 null.
 */
export function defaultLineId(lines: readonly Line[], preferredId: string): string | null {
  if (lines.some((line) => line.id === preferredId)) return preferredId;
  const building = lines.find((line) => line.sections.some((section) => tierOf(section.stage) === 1));
  return building?.id ?? null;
}

/** 개통 목표 "YYYY" · "YYYY-MM" 을 읽는다. null 이거나 다른 꼴이면 null. */
export function parseTargetOpen(value: string | null): { year: number; month: number | null } | null {
  if (value === null) return null;
  const found = /^(\d{4})(?:-(\d{2}))?$/.exec(value);
  if (found === null) return null;
  const month = found[2] === undefined ? null : Number(found[2]);
  if (month !== null && (month < 1 || month > 12)) return null;
  return { year: Number(found[1]), month };
}

/** 개통 목표의 연도. 미정이면 null. */
export function targetYear(value: string | null): number | null {
  return parseTargetOpen(value)?.year ?? null;
}

/** 정렬 값. 연도만 적힌 것은 그 해의 맨 뒤(월이 적힌 것 다음)로 본다. 미정은 무한대. */
function sortKey(value: string | null): number {
  const parsed = parseTargetOpen(value);
  if (parsed === null) return Number.POSITIVE_INFINITY;
  return parsed.year * 100 + (parsed.month ?? 13);
}

/** 개통 목표 비교 — 이른 것이 앞, 미정은 맨 뒤. */
export function compareTargetOpen(a: string | null, b: string | null): number {
  const ka = sortKey(a);
  const kb = sortKey(b);
  if (ka === kb) return 0;
  return ka < kb ? -1 : 1;
}

/** 구간을 개통 목표 순으로 늘어놓은 새 배열. 같은 값끼리는 원래 순서를 지킨다. */
export function sortByTargetOpen(sections: readonly FlatSection[]): FlatSection[] {
  return [...sections].sort((a, b) => compareTargetOpen(a.section.target_open, b.section.target_open));
}

/** 한 노선의 구간을 개통 목표 순으로 (F7 — 같은 노선의 구간 비교). */
export function sectionsOfLine(line: Line): Section[] {
  return [...line.sections].sort((a, b) => compareTargetOpen(a.target_open, b.target_open));
}

/**
 * 연도 필터 판정 (F14).
 * - 개통 목표가 있으면: 상한이 없거나(null) 연도가 상한 이하일 때 통과.
 * - 미정이면: `includeUndated` 일 때만 통과 — 상한과 무관하다.
 */
export function passesYear(targetOpen: string | null, yearMax: number | null, includeUndated: boolean): boolean {
  const year = targetYear(targetOpen);
  if (year === null) return includeUndated;
  return yearMax === null || year <= yearMax;
}

/** 연도 필터를 통과한 구간만. */
export function filterByYear(
  sections: readonly FlatSection[],
  yearMax: number | null,
  includeUndated: boolean,
): FlatSection[] {
  return sections.filter((f) => passesYear(f.section.target_open, yearMax, includeUndated));
}

/** 개통 목표 연도의 최소·최대 — 연도 슬라이더의 범위. 개통 목표가 하나도 없으면 null. */
export function yearRange(sections: readonly FlatSection[]): { min: number; max: number } | null {
  const years = sections.map((f) => targetYear(f.section.target_open)).filter((y): y is number => y !== null);
  if (years.length === 0) return null;
  return { min: Math.min(...years), max: Math.max(...years) };
}

/** 개통 목표 표시: "2028" → "2028", "2028-12" → "2028년 12월", null → "미정". */
export function formatTargetOpen(value: string | null): string {
  const parsed = parseTargetOpen(value);
  if (parsed === null) return "미정";
  if (parsed.month === null) return String(parsed.year);
  return `${parsed.year}년 ${parsed.month}월`;
}

/** 기준일 표시: "2026-07-21" → "2026년 7월 21일", "2026-09" → "2026년 9월". 다른 꼴은 그대로. */
export function formatAsOf(value: string): string {
  const found = /^(\d{4})-(\d{2})(?:-(\d{2}))?$/.exec(value);
  if (found === null) return value;
  const head = `${found[1]}년 ${Number(found[2])}월`;
  return found[3] === undefined ? head : `${head} ${Number(found[3])}일`;
}

/** 지도에 그릴 선형이 있는 구간인가. `none` 만 거짓이다. */
export function hasGeometry(section: Section): boolean {
  return section.geometry_kind !== "none";
}

/** sections.geojson feature 가 그리는 구간 id 들. 공유 선형(osm-line)은 여러 개다. */
export function sectionIdsOfFeature(props: SectionFeatureProps): string[] {
  return props.geometry_kind === "osm-line" ? [...props.section_ids] : [props.section_id];
}

/** 공정률을 뜻하는 키 — 데이터에 있으면 안 된다. */
const PERCENT_KEY = /progress|percent|pct|rate|공정/i;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function fail(where: string, field: string, why: string): never {
  throw new Error(`lines.json ${where}: ${field} — ${why}`);
}

function checkSection(raw: unknown, lineId: string, seen: Set<string>): void {
  if (!isRecord(raw)) fail(lineId, "sections", "구간이 객체가 아니다");
  const id = typeof raw.id === "string" && raw.id !== "" ? raw.id : fail(lineId, "id", "구간 id 가 없다");
  if (seen.has(id)) fail(id, "id", "구간 id 가 겹친다");
  seen.add(id);
  for (const key of ["from", "to", "kind"]) {
    if (typeof raw[key] !== "string" || raw[key] === "") fail(id, key, "빈 값");
  }
  if (!STAGES.includes(raw.stage as Stage)) fail(id, "stage", "1~7 이 아니다");
  if (raw.target_open !== null && (typeof raw.target_open !== "string" || parseTargetOpen(raw.target_open) === null)) {
    fail(id, "target_open", "YYYY · YYYY-MM · null 이 아니다");
  }
  if (typeof raw.as_of !== "string" || !/^\d{4}-\d{2}(-\d{2})?$/.test(raw.as_of)) {
    fail(id, "as_of", "기준일이 없다");
  }
  if (!Array.isArray(raw.sources) || raw.sources.length === 0) fail(id, "sources", "출처가 없다");
  for (const source of raw.sources as unknown[]) {
    if (!isRecord(source) || typeof source.title !== "string" || typeof source.url !== "string") {
      fail(id, "sources", "title·url 이 없다");
    }
    if (!/^https?:\/\//.test(source.url)) fail(id, "sources", "url 이 http(s) 가 아니다");
  }
  if (!GEOMETRY_KINDS.includes(raw.geometry_kind as GeometryKind)) fail(id, "geometry_kind", "모르는 값");
  if (!Array.isArray(raw.nearby_stations)) fail(id, "nearby_stations", "배열이 아니다");
  if (raw.plan_status !== undefined && raw.plan_status !== "draft") fail(id, "plan_status", "draft 가 아니다");
  for (const key of Object.keys(raw)) {
    if (PERCENT_KEY.test(key)) fail(id, key, "공정률은 싣지 않는다");
  }
}

/**
 * lines.json 을 검사해 `LinesDoc` 로 돌려준다. 어긋나면 오류를 던진다 —
 * 빌드 때 page.tsx 가 부르므로 출처·기준일이 없는 구간이 있으면 빌드가 실패한다 (SPEC N2).
 * 정식 검증기는 pipeline/lines_schema.py 이고, 이것은 화면이 기대는 필드만 본다.
 */
export function parseLinesDoc(raw: unknown): LinesDoc {
  if (!isRecord(raw)) fail("문서", "(root)", "객체가 아니다");
  if (typeof raw.as_of !== "string") fail("문서", "as_of", "기준일이 없다");
  if (!Array.isArray(raw.lines)) fail("문서", "lines", "배열이 아니다");
  const seenLines = new Set<string>();
  const seenSections = new Set<string>();
  for (const line of raw.lines as unknown[]) {
    if (!isRecord(line)) fail("문서", "lines", "노선이 객체가 아니다");
    const lineId = typeof line.id === "string" && line.id !== "" ? line.id : fail("문서", "id", "노선 id 가 없다");
    if (seenLines.has(lineId)) fail(lineId, "id", "노선 id 가 겹친다");
    seenLines.add(lineId);
    if (typeof line.name !== "string" || line.name === "") fail(lineId, "name", "빈 값");
    if (!Array.isArray(line.videos)) fail(lineId, "videos", "배열이 아니다");
    if (!Array.isArray(line.sections) || line.sections.length === 0) fail(lineId, "sections", "구간이 없다");
    for (const section of line.sections as unknown[]) checkSection(section, lineId, seenSections);
  }
  return raw as unknown as LinesDoc;
}

/** 위치 미정 경유지(수립안 노선도에 이름만)의 이름표 — 노선도 이름 뒤에 「위치 미정」. */
export function undecidedLabel(planName: string): string {
  return `${planName} · 위치 미정`;
}

/** 받침이 있으면 "으로", 없거나 ㄹ 받침이면 "로". 한글이 아닌 끝 글자는 "로". */
export function withRo(word: string): string {
  const code = word.charCodeAt(word.length - 1) - 0xac00;
  if (code < 0 || code > 11171) return `${word}로`;
  const jong = code % 28;
  return jong === 0 || jong === 8 ? `${word}로` : `${word}으로`;
}

/**
 * 위치 미정 경유지의 안내 한 줄. 사실만 쓴다 — 노선도에 이름만 있고, 지도의 점은 임시라는 것.
 * @param stop 위치 미정 표식이 붙은 가까운 역 항목
 */
export function undecidedNote(stop: NearbyStation): string {
  const plan = stop.plan_name ?? stop.station;
  return `수립안 노선도에는 '${plan}'${withRo(plan).slice(plan.length)}만 나와 정확한 역 위치는 정해지지 않았습니다. 지도는 기존 ${stop.station}역 근처에 임시로 그렸습니다.`;
}
