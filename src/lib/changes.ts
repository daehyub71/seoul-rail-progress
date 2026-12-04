/**
 * 변경 묶음 순수 로직 (SPEC F17~F20) — 띠에 띄울 묶음 고르기, 구간 표식, 개수, 묶기.
 *
 * 공유 파일이다 — 레인 혼자 고치지 않는다.
 */
import { isHttpUrl } from "./news";
import type { ChangeItem, ChangeKind, ChangeMark, ChangeSet, ChangesDoc } from "./types";

/** 변경 띠와 표식을 띄워 두는 날 수 (F17). */
export const CHANGE_BANNER_DAYS = 60;

/** 목록의 묶음 — 이 순서로 보인다. */
export type ChangeGroupKey = "new" | "changed" | "removed" | "candidate";

export const CHANGE_GROUP_ORDER: readonly ChangeGroupKey[] = ["new", "changed", "removed", "candidate"];

/** 묶음 제목. */
export const CHANGE_GROUP_TITLE: Record<ChangeGroupKey, string> = {
  new: "새로 생김",
  changed: "범위 · 이름이 바뀜",
  removed: "빠짐",
  candidate: "추가검토 (계획 반영 아님)",
};

/** 표식 글자 — 색에만 기대지 않도록 늘 글자를 함께 쓴다 (N4). */
export const CHANGE_GROUP_BADGE: Record<ChangeGroupKey, string> = {
  new: "NEW",
  changed: "바뀜",
  removed: "빠짐",
  candidate: "추가검토",
};

/** 구간 표식 글자. */
export const CHANGE_MARK_BADGE: Record<ChangeMark, string> = { new: "NEW", changed: "바뀜" };

/** 종류 → 묶음. scope·rename 은 한 묶음(바뀜)이다. */
export function groupOf(kind: ChangeKind): ChangeGroupKey {
  if (kind === "scope" || kind === "rename") return "changed";
  return kind;
}

function daysBetween(from: string, to: string): number {
  return Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000);
}

/**
 * 띠에 띄울 묶음 — 변경일이 오늘에서 `days` 일 안인 것 가운데 가장 새것. 없으면 null.
 * 변경일이 오늘보다 뒤인 묶음은 띄우지 않는다.
 */
export function activeChangeSet(doc: ChangesDoc, today: string, days: number = CHANGE_BANNER_DAYS): ChangeSet | null {
  const live = doc.sets.filter((set) => {
    const age = daysBetween(set.date, today);
    return age >= 0 && age <= days;
  });
  if (live.length === 0) return null;
  return live.reduce((best, set) => (set.date > best.date ? set : best));
}

/** 구간 id → 표식. 한 구간에 new 와 바뀜이 함께 있으면 new 가 이긴다. 구간이 없는 항목은 건너뛴다. */
export function changeMarks(set: ChangeSet | null): Map<string, ChangeMark> {
  const marks = new Map<string, ChangeMark>();
  if (set === null) return marks;
  for (const item of set.items) {
    if (item.section_id === null) continue;
    const group = groupOf(item.kind);
    if (group === "new") marks.set(item.section_id, "new");
    else if (group === "changed" && !marks.has(item.section_id)) marks.set(item.section_id, "changed");
  }
  return marks;
}

/** 묶음별 항목 수. */
export function changeCounts(set: ChangeSet): Record<ChangeGroupKey, number> {
  const counts: Record<ChangeGroupKey, number> = { new: 0, changed: 0, removed: 0, candidate: 0 };
  for (const item of set.items) counts[groupOf(item.kind)] += 1;
  return counts;
}

/**
 * 띠에 적는 숫자 (F17) — 구간 수로 센다. 한 사업이 여러 구간이어도 사업 수로 읽히지 않게 한다.
 * newSections: 새 구간 · changedSections: 바뀐 구간 · unplaced: 새로 생겼지만 구간을 아직 싣지 못한 사업.
 */
export function bannerCounts(set: ChangeSet): { newSections: number; changedSections: number; unplaced: number } {
  const marks = changeMarks(set);
  let newSections = 0;
  for (const mark of marks.values()) if (mark === "new") newSections += 1;
  const unplaced = set.items.filter((item) => item.kind === "new" && item.section_id === null).length;
  return { newSections, changedSections: marks.size - newSections, unplaced };
}

/** 목록용 — 묶음 순서대로, 빈 묶음은 뺀다. 묶음 안의 순서는 파일 순서 그대로다. */
export function groupItems(set: ChangeSet): { key: ChangeGroupKey; items: ChangeItem[] }[] {
  return CHANGE_GROUP_ORDER.map((key) => ({ key, items: set.items.filter((item) => groupOf(item.kind) === key) })).filter(
    (group) => group.items.length > 0,
  );
}

/** 그 구간의 변경 내역 — 구간 상세의 「이전 → 이후」 (F20). 새 묶음이 앞이다. */
export function changesOfSection(doc: ChangesDoc, sectionId: string): { set: ChangeSet; item: ChangeItem }[] {
  return doc.sets.flatMap((set) =>
    set.items.filter((item) => item.section_id === sectionId).map((item) => ({ set, item })),
  );
}

const KINDS: readonly ChangeKind[] = ["new", "scope", "rename", "removed", "candidate"];

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function textOrNull(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

/**
 * changes.json 을 읽는다. 모양이 어긋난 묶음·항목은 버리고 나머지만 싣는다 — 화면이 깨지지 않게.
 * (저장소의 엄격한 검사는 pipeline/changes_schema.py 가 한다.)
 */
export function parseChangesDoc(raw: unknown): ChangesDoc {
  const empty: ChangesDoc = { updated: "", sets: [] };
  if (!isRecord(raw) || !Array.isArray(raw.sets)) return empty;
  const sets: ChangeSet[] = [];
  for (const rawSet of raw.sets as unknown[]) {
    if (!isRecord(rawSet) || typeof rawSet.id !== "string" || typeof rawSet.title !== "string") continue;
    if (typeof rawSet.date !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(rawSet.date)) continue;
    if (rawSet.status !== "draft" && rawSet.status !== "final") continue;
    const sources = (Array.isArray(rawSet.sources) ? (rawSet.sources as unknown[]) : []).flatMap((source) =>
      isRecord(source) && typeof source.title === "string" && typeof source.url === "string" && isHttpUrl(source.url)
        ? [{ title: source.title, url: source.url }]
        : [],
    );
    const items = (Array.isArray(rawSet.items) ? (rawSet.items as unknown[]) : []).flatMap((item): ChangeItem[] => {
      if (!isRecord(item) || typeof item.label !== "string" || item.label === "") return [];
      if (!KINDS.includes(item.kind as ChangeKind)) return [];
      return [
        {
          kind: item.kind as ChangeKind,
          line_id: textOrNull(item.line_id),
          section_id: textOrNull(item.section_id),
          label: item.label,
          before: textOrNull(item.before),
          after: textOrNull(item.after),
          note: textOrNull(item.note),
        },
      ];
    });
    sets.push({ id: rawSet.id, date: rawSet.date, title: rawSet.title, status: rawSet.status, sources, items });
  }
  return { updated: typeof raw.updated === "string" ? raw.updated : "", sets };
}
