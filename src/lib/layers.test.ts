import { describe, expect, it } from "vitest";

import {
  type LayerAction,
  type LayerState,
  createLayerState,
  existingAllState,
  isExistingVisible,
  isSectionVisible,
  layersReducer,
  visibleSections,
} from "./layers";
import { flattenSections } from "./lines";
import { TEST_LINES } from "./testdata";

const FLAT = flattenSections(TEST_LINES);
const NAMES = ["1호선", "2호선", "기타 철도"];
const run = (actions: LayerAction[], from: LayerState = createLayerState()) =>
  actions.reduce(layersReducer, from);
const ids = (state: LayerState) => visibleSections(state, FLAT).map((f) => f.section.id);

describe("처음 상태", () => {
  it("기존 노선 전부 켬 · 등급 3종 켬 · 연도 상한 없음 · 미정 포함 · 고른 것 없음", () => {
    expect(createLayerState()).toEqual({
      changedOnly: false,
      existingOff: [],
      tiers: { 1: true, 2: true, 3: true },
      yearMax: null,
      includeUndated: true,
      selectedLineId: null,
      selectedSectionId: null,
    });
  });
  it("일부만 덮어쓸 수 있다", () => {
    expect(createLayerState({ selectedLineId: "garam" }).selectedLineId).toBe("garam");
  });
});

describe("기존 노선", () => {
  it("노선별 토글 — 끄고 다시 켠다", () => {
    const off = run([{ type: "existing/toggle", name: "2호선" }]);
    expect(isExistingVisible(off, "2호선")).toBe(false);
    expect(isExistingVisible(off, "1호선")).toBe(true);
    const on = run([{ type: "existing/toggle", name: "2호선" }], off);
    expect(isExistingVisible(on, "2호선")).toBe(true);
    expect(on.existingOff).toEqual([]);
  });
  it("existing/set — 이미 켜진 노선을 켜도 그대로 (환승역에서 노선 켜기, F6)", () => {
    const state = run([
      { type: "existing/set", name: "1호선", on: false },
      { type: "existing/set", name: "1호선", on: false },
      { type: "existing/set", name: "2호선", on: true },
    ]);
    expect(state.existingOff).toEqual(["1호선"]);
    expect(run([{ type: "existing/set", name: "1호선", on: true }], state).existingOff).toEqual([]);
  });
  it("전체 토글 — 모두 끄고 모두 켠다", () => {
    const off = run([{ type: "existing/setAll", names: NAMES, on: false }]);
    expect(NAMES.map((n) => isExistingVisible(off, n))).toEqual([false, false, false]);
    const on = run([{ type: "existing/setAll", names: NAMES, on: true }], off);
    expect(on.existingOff).toEqual([]);
  });
  it("existingAllState — 전체 체크박스의 세 상태", () => {
    expect(existingAllState(createLayerState(), NAMES)).toBe("all");
    expect(existingAllState(run([{ type: "existing/toggle", name: "1호선" }]), NAMES)).toBe("some");
    expect(
      existingAllState(run([{ type: "existing/setAll", names: NAMES, on: false }]), NAMES),
    ).toBe("none");
  });
});

describe("등급", () => {
  it("등급 토글은 그 등급만 바꾼다", () => {
    const state = run([{ type: "tier/toggle", tier: 2 }]);
    expect(state.tiers).toEqual({ 1: true, 2: false, 3: true });
    expect(run([{ type: "tier/toggle", tier: 2 }], state).tiers[2]).toBe(true);
  });
  it("끈 등급의 구간은 보이지 않는다", () => {
    expect(ids(run([{ type: "tier/toggle", tier: 3 }]))).toEqual([
      "garam-1",
      "garam-2",
      "naru-1",
      "naru-2",
    ]);
  });
});

describe("개통 연도", () => {
  it("연도 상한", () => {
    expect(ids(run([{ type: "year/setMax", year: 2028 }]))).toEqual([
      "garam-1",
      "garam-3",
      "naru-1",
      "naru-2",
      "maru-1",
    ]);
  });
  it("미정 빼기", () => {
    expect(ids(run([{ type: "undated/set", on: false }]))).toEqual(["garam-1", "garam-2", "naru-1"]);
  });
  it("상한 + 미정 빼기 + 등급", () => {
    const state = run([
      { type: "year/setMax", year: 2030 },
      { type: "undated/set", on: false },
      { type: "tier/toggle", tier: 1 },
    ]);
    expect(ids(state)).toEqual([]);
  });
  it("상한을 null 로 되돌리면 제한이 없다", () => {
    const state = run([
      { type: "year/setMax", year: 2027 },
      { type: "year/setMax", year: null },
    ]);
    expect(ids(state)).toHaveLength(6);
  });
});

describe("고르기", () => {
  it("노선을 고르면 고른 구간은 비운다", () => {
    const state = run([
      { type: "section/select", lineId: "garam", sectionId: "garam-2" },
      { type: "line/select", lineId: "naru" },
    ]);
    expect(state.selectedLineId).toBe("naru");
    expect(state.selectedSectionId).toBeNull();
  });
  it("구간을 고르면 그 노선도 고른다", () => {
    const state = run([{ type: "section/select", lineId: "garam", sectionId: "garam-2" }]);
    expect(state).toMatchObject({ selectedLineId: "garam", selectedSectionId: "garam-2" });
  });
  it("section/clear 는 구간만 비우고 노선은 둔다", () => {
    const state = run([
      { type: "section/select", lineId: "garam", sectionId: "garam-2" },
      { type: "section/clear" },
    ]);
    expect(state).toMatchObject({ selectedLineId: "garam", selectedSectionId: null });
  });
  it("line/select null 은 둘 다 비운다", () => {
    const state = run([
      { type: "section/select", lineId: "garam", sectionId: "garam-2" },
      { type: "line/select", lineId: null },
    ]);
    expect(state).toMatchObject({ selectedLineId: null, selectedSectionId: null });
  });
  it("고르는 것은 표시 여부를 바꾸지 않는다", () => {
    expect(ids(run([{ type: "line/select", lineId: "garam" }]))).toHaveLength(6);
  });
});

describe("isSectionVisible", () => {
  it("개통한 구간(7단계)은 신규 구간으로 보이지 않는다", () => {
    const opened = { ...FLAT[0], tier: "open" as const };
    expect(isSectionVisible(createLayerState(), opened)).toBe(false);
  });
  it("reducer 는 상태를 고쳐 쓰지 않는다", () => {
    const before = createLayerState();
    const snapshot = JSON.stringify(before);
    run(
      [
        { type: "existing/toggle", name: "1호선" },
        { type: "tier/toggle", tier: 1 },
        { type: "year/setMax", year: 2030 },
      ],
      before,
    );
    expect(JSON.stringify(before)).toBe(snapshot);
  });
});
