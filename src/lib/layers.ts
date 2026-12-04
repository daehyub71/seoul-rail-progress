/**
 * 표시 상태 — page 수준의 useReducer 하나가 이 상태를 들고 모든 컴포넌트에 내려준다.
 *
 * 공유 파일이다 — 레인 혼자 고치지 않는다 (docs/WEB_CONTRACT.md §6).
 */
import { passesYear } from "./lines";
import type { FlatSection, Tier } from "./types";

export interface LayerState {
  /** 꺼 둔 기존 노선 이름(existing.geojson 의 name). 빈 배열이면 전부 켜져 있다. */
  existingOff: string[];
  /** 등급별 표시 (F5). */
  tiers: Record<Tier, boolean>;
  /** 개통 목표 연도 상한 (F14). null 이면 제한 없음. */
  yearMax: number | null;
  /** 개통 목표가 미정인 구간도 보일지. */
  includeUndated: boolean;
  /** 고른 노선 id. */
  selectedLineId: string | null;
  /** 고른 구간 id — 있으면 구간 상세가 열린다. 항상 `selectedLineId` 노선의 구간이다. */
  selectedSectionId: string | null;
  /** 「이번 변경만 보기」 (F19) — 켜면 변경 표식이 있는 구간만 보인다. */
  changedOnly: boolean;
}

export type LayerAction =
  /** 기존 노선 하나를 켜고 끈다 (F4). */
  | { type: "existing/toggle"; name: string }
  /** 기존 노선 하나를 정한 값으로 — 환승역을 누르면 그 노선을 켠다 (F6). */
  | { type: "existing/set"; name: string; on: boolean }
  /** 기존 노선 전체 토글 (F3). `names` 는 기존 노선 이름 전부. */
  | { type: "existing/setAll"; names: string[]; on: boolean }
  /** 등급 하나를 켜고 끈다 (F5). */
  | { type: "tier/toggle"; tier: Tier }
  /** 개통 연도 상한. null 이면 제한을 푼다 (F14). */
  | { type: "year/setMax"; year: number | null }
  /** 미정 포함 여부 (F14). */
  | { type: "undated/set"; on: boolean }
  /** 노선을 고른다. 고른 구간은 비운다. null 이면 둘 다 비운다. */
  | { type: "line/select"; lineId: string | null }
  /** 구간을 고른다(그 노선도 함께). 구간 상세가 열린다 (F7). */
  | { type: "section/select"; lineId: string; sectionId: string }
  /** 구간 상세를 닫는다. 고른 노선은 그대로 둔다. */
  | { type: "section/clear" }
  /** 「이번 변경만 보기」를 켜고 끈다 (F19). */
  | { type: "changed/set"; on: boolean };

/** 처음 상태: 기존 노선 전부 켬 · 등급 3종 켬 · 연도 상한 없음 · 미정 포함 · 고른 것 없음. */
export function createLayerState(overrides: Partial<LayerState> = {}): LayerState {
  return {
    existingOff: [],
    tiers: { 1: true, 2: true, 3: true },
    yearMax: null,
    includeUndated: true,
    selectedLineId: null,
    selectedSectionId: null,
    changedOnly: false,
    ...overrides,
  };
}

function setExisting(off: string[], name: string, on: boolean): string[] {
  const without = off.filter((n) => n !== name);
  return on ? without : [...without, name];
}

/** 표시 상태 reducer. 상태를 고쳐 쓰지 않고 새 객체를 돌려준다. */
export function layersReducer(state: LayerState, action: LayerAction): LayerState {
  switch (action.type) {
    case "existing/toggle":
      return {
        ...state,
        existingOff: setExisting(state.existingOff, action.name, state.existingOff.includes(action.name)),
      };
    case "existing/set":
      return { ...state, existingOff: setExisting(state.existingOff, action.name, action.on) };
    case "existing/setAll":
      return { ...state, existingOff: action.on ? [] : [...action.names] };
    case "tier/toggle":
      return { ...state, tiers: { ...state.tiers, [action.tier]: !state.tiers[action.tier] } };
    case "year/setMax":
      return { ...state, yearMax: action.year };
    case "undated/set":
      return { ...state, includeUndated: action.on };
    case "line/select":
      return { ...state, selectedLineId: action.lineId, selectedSectionId: null };
    case "section/select":
      return { ...state, selectedLineId: action.lineId, selectedSectionId: action.sectionId };
    case "section/clear":
      return { ...state, selectedSectionId: null };
    case "changed/set":
      return { ...state, changedOnly: action.on };
  }
}

/** 기존 노선이 켜져 있는가. */
export function isExistingVisible(state: LayerState, name: string): boolean {
  return !state.existingOff.includes(name);
}

/** 전체 체크박스의 상태: 모두 켜짐 · 일부 · 모두 꺼짐. */
export function existingAllState(state: LayerState, names: readonly string[]): "all" | "some" | "none" {
  const on = names.filter((name) => isExistingVisible(state, name)).length;
  if (on === names.length) return "all";
  return on === 0 ? "none" : "some";
}

/**
 * 구간이 보이는가 — 등급 토글과 연도 필터, 「이번 변경만 보기」를 모두 통과해야 한다.
 * 지도·노선 고르기·개통 일정 표가 같은 판정을 쓴다. 고른 노선·구간인지는 보지 않는다.
 * 개통한 구간(7단계)은 신규 구간이 아니므로 보이지 않는다.
 */
export function isSectionVisible(state: LayerState, flat: FlatSection): boolean {
  if (flat.tier === "open") return false;
  if (!state.tiers[flat.tier]) return false;
  if (state.changedOnly && (flat.change ?? null) === null) return false;
  return passesYear(flat.section.target_open, state.yearMax, state.includeUndated);
}

/** 보이는 구간만. */
export function visibleSections(state: LayerState, sections: readonly FlatSection[]): FlatSection[] {
  return sections.filter((flat) => isSectionVisible(state, flat));
}
