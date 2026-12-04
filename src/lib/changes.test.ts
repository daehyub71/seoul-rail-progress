import { describe, expect, it } from "vitest";

import {
  activeChangeSet,
  bannerCounts,
  changeCounts,
  changeMarks,
  changesOfSection,
  groupItems,
  groupOf,
  parseChangesDoc,
} from "./changes";
import { createLayerState, isSectionVisible, layersReducer } from "./layers";
import { flattenSections } from "./lines";
import { TEST_CHANGES, TEST_LINES } from "./testdata";
import type { ChangeItem, ChangeSet } from "./types";

const item = (over: Partial<ChangeItem>): ChangeItem => ({
  kind: "new",
  line_id: null,
  section_id: null,
  label: "항목",
  before: null,
  after: null,
  note: null,
  ...over,
});
const set = (over: Partial<ChangeSet>): ChangeSet => ({
  id: "s",
  date: "2026-12-04",
  title: "묶음",
  status: "draft",
  sources: [],
  items: [],
  ...over,
});

describe("activeChangeSet", () => {
  const doc = { updated: "", sets: [set({ id: "old", date: "2026-09-01" }), set({ id: "now", date: "2026-12-04" })] };
  it("60일 안의 가장 새 묶음을 고른다", () => {
    expect(activeChangeSet(doc, "2026-12-04")?.id).toBe("now");
    expect(activeChangeSet(doc, "2027-02-02")?.id).toBe("now");
  });
  it("60일이 지나면 내린다", () => {
    expect(activeChangeSet(doc, "2027-02-03")).toBeNull();
  });
  it("변경일이 오늘보다 뒤면 띄우지 않는다", () => {
    expect(activeChangeSet(doc, "2026-12-03")).toBeNull();
    expect(activeChangeSet({ updated: "", sets: [] }, "2026-12-04")).toBeNull();
  });
});

describe("changeMarks · changeCounts · groupItems", () => {
  const s = set({
    items: [
      item({ kind: "scope", section_id: "a-1" }),
      item({ kind: "new", section_id: "a-1" }),
      item({ kind: "rename", section_id: "b-1" }),
      item({ kind: "new" }),
      item({ kind: "removed" }),
      item({ kind: "candidate" }),
    ],
  });
  it("구간 표식 — new 가 바뀜을 이기고, 구간 없는 항목은 표식이 없다", () => {
    const marks = changeMarks(s);
    expect(marks.get("a-1")).toBe("new");
    expect(marks.get("b-1")).toBe("changed");
    expect(marks.size).toBe(2);
    expect(changeMarks(null).size).toBe(0);
  });
  it("묶음별 개수", () => {
    expect(changeCounts(s)).toEqual({ new: 2, changed: 2, removed: 1, candidate: 1 });
  });
  it("scope·rename 은 한 묶음이고 빈 묶음은 빠진다", () => {
    expect(groupOf("scope")).toBe("changed");
    expect(groupItems(s).map((g) => [g.key, g.items.length])).toEqual([
      ["new", 2],
      ["changed", 2],
      ["removed", 1],
      ["candidate", 1],
    ]);
    expect(groupItems(set({ items: [item({ kind: "removed" })] })).map((g) => g.key)).toEqual(["removed"]);
  });
});

describe("bannerCounts", () => {
  it("구간 수로 세고, 구간 없는 새 사업은 따로 센다", () => {
    expect(bannerCounts(TEST_CHANGES.sets[0])).toEqual({ newSections: 1, changedSections: 1, unplaced: 1 });
  });
});

describe("changesOfSection", () => {
  it("그 구간의 항목만, 묶음과 함께 돌려준다", () => {
    const found = changesOfSection(TEST_CHANGES, "garam-3");
    expect(found).toHaveLength(1);
    expect(found[0].item.kind).toBe("new");
    expect(found[0].set.id).toBe(TEST_CHANGES.sets[0].id);
    expect(changesOfSection(TEST_CHANGES, "없는-구간")).toEqual([]);
  });
});

describe("parseChangesDoc", () => {
  it("없는 파일·깨진 모양이면 빈 문서", () => {
    expect(parseChangesDoc(null)).toEqual({ updated: "", sets: [] });
    expect(parseChangesDoc({ sets: "x" })).toEqual({ updated: "", sets: [] });
  });
  it("어긋난 묶음·항목·출처만 버린다", () => {
    const doc = parseChangesDoc({
      updated: "2026-12-04",
      sets: [
        { id: "ok", date: "2026-12-04", title: "t", status: "draft", sources: [{ title: "a", url: "javascript:alert(1)" }, { title: "b", url: "https://example.com" }], items: [{ kind: "new", label: "x" }, { kind: "모름", label: "y" }, { kind: "new", label: "" }] },
        { id: "bad-date", date: "12월 4일", title: "t", status: "draft", sources: [], items: [] },
        { id: "bad-status", date: "2026-12-04", title: "t", status: "초안", sources: [], items: [] },
      ],
    });
    expect(doc.sets.map((s) => s.id)).toEqual(["ok"]);
    expect(doc.sets[0].sources).toEqual([{ title: "b", url: "https://example.com" }]);
    expect(doc.sets[0].items).toEqual([item({ label: "x" })]);
  });
  it("TEST_CHANGES 는 그대로 통과한다", () => {
    expect(parseChangesDoc(TEST_CHANGES)).toEqual(TEST_CHANGES);
  });
});

describe("이번 변경만 보기 (F19)", () => {
  const marks = changeMarks(TEST_CHANGES.sets[0]);
  const flats = flattenSections(TEST_LINES, marks);
  it("flattenSections 가 표식을 붙인다", () => {
    expect(flats.find((f) => f.section.id === "garam-3")?.change).toBe("new");
    expect(flats.find((f) => f.section.id === "garam-1")?.change ?? null).toBeNull();
    expect(flattenSections(TEST_LINES).every((f) => (f.change ?? null) === null)).toBe(true);
  });
  it("켜면 표식이 있는 구간만 보인다", () => {
    const on = layersReducer(createLayerState(), { type: "changed/set", on: true });
    expect(on.changedOnly).toBe(true);
    const visible = flats.filter((f) => isSectionVisible(on, f)).map((f) => f.section.id);
    expect(visible.length).toBeGreaterThan(0);
    expect(visible.every((id) => marks.has(id))).toBe(true);
    const off = layersReducer(on, { type: "changed/set", on: false });
    expect(flats.filter((f) => isSectionVisible(off, f)).length).toBeGreaterThan(visible.length);
  });
});
