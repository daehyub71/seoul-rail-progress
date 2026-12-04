/**
 * 색·선 모양 상수 — DESIGN §3 과 합의된 시안(docs/mockups/concept-ui-preview.html).
 *
 * Leaflet 은 선 색을 속성에 직접 써넣어 CSS 변수가 해석되지 않으므로 지도는 이 상수를 쓴다.
 * 같은 값이 globals.css 의 토큰에도 있다 — 한쪽을 바꾸면 다른 쪽도 바꾼다.
 * 공유 파일이다 — 레인 혼자 고치지 않는다 (docs/WEB_CONTRACT.md §6).
 */
import type { Tier } from "./types";

/** DESIGN §3 · 시안 :root 의 색. */
export const COLORS = {
  bg: "#0A0C10",
  map: "#0E1116",
  river: "#152238",
  ink: "#F4F1E8",
  muted: "#969DAB",
  rule: "#2A303B",
  amber: "#F5A524",
  amberPale: "#FFDFA0",
  warn: "#FF8A65",
  /** 신규 노선 선 아래에 까는 테두리 — 바탕색과 같다. */
  casing: "#0E1116",
  /** 강조색 위의 글자. */
  onAmber: "#17130A",
  stationDot: "#FFFFFF",
} as const;

/** existing.geojson 에서 색을 따로 정하지 않은 철도 묶음의 이름. */
export const OTHER_RAIL_NAME = "기타 철도";
const OTHER_RAIL_COLOR = "#56617A";

/**
 * 운영 노선 이름(existing.geojson 의 name) → 노선색.
 * docs/mockups/build_concept_data.py 의 EXISTING 표에서 옮겼다
 * (그 표의 "GTX-A (운영)"은 데이터에서 "GTX-A").
 */
export const EXISTING_LINE_COLORS: Readonly<Record<string, string>> = {
  "1호선": "#2C6FCF",
  "2호선": "#00A84D",
  "3호선": "#EF7C1C",
  "4호선": "#00A5DE",
  "5호선": "#996CAC",
  "6호선": "#CD7C2F",
  "7호선": "#8A9A00",
  "8호선": "#E6186C",
  "9호선": "#BDB092",
  신분당선: "#D4003B",
  수인분당선: "#FABE00",
  경의중앙선: "#77C4A3",
  경춘선: "#0C8E72",
  공항철도: "#0090D2",
  경강선: "#3D7BE0",
  서해선: "#81A914",
  "인천 1호선": "#7CA8D5",
  "인천 2호선": "#ED8B00",
  "GTX-A": "#B07AA8",
  경전철: "#9BB83A",
  [OTHER_RAIL_NAME]: OTHER_RAIL_COLOR,
};

/** 운영 노선의 색. 표에 없는 이름은 기타 철도 색. */
export function existingLineColor(name: string): string {
  return EXISTING_LINE_COLORS[name] ?? OTHER_RAIL_COLOR;
}

/**
 * 운영 역 CSV 의 노선 표기 → 기존 노선 이름.
 * 선구 이름은 EXISTING 표의 묶음을 따랐고, 아래 둘은 CSV 고유 표기다.
 */
const CSV_LINE_ALIASES: Readonly<Record<string, string>> = {
  경부선: "1호선",
  경인선: "1호선",
  경원선: "1호선",
  일산선: "3호선",
  과천선: "4호선",
  안산선: "4호선",
  진접선: "4호선",
  하남선: "5호선",
  별내선: "8호선",
  분당선: "수인분당선",
  수인선: "수인분당선",
  경의선: "경의중앙선",
  중앙선: "경의중앙선",
  "9호선2~3단계": "9호선",
  "공항철도 1호선": "공항철도",
  // 신림선은 경전철 묶음 (pipeline/naming.py 의 경전철 표기와 같다)
  신림선: "경전철",
  // 우이신설선은 경전철 묶음이다 (신림선과 같다)
  우이신설선: "경전철",
};

/**
 * `nearby_stations[].lines` 의 표기를 화면의 기존 노선 이름(existing.geojson 의 name)으로 바꾼다.
 * 모르는 이름은 null — 짐작해 잇지 않는다.
 */
export function existingLineNameOf(csvName: string): string | null {
  if (csvName !== OTHER_RAIL_NAME && csvName in EXISTING_LINE_COLORS) return csvName;
  return CSV_LINE_ALIASES[csvName] ?? null;
}

export interface TierLineStyle {
  color: string;
  /** Leaflet dashArray. null 이면 실선. */
  dashArray: string | null;
  /** 고른 노선일 때의 불투명도. 고르지 않은 노선은 `LINE_STYLE.unselectedOpacity` 를 곱한다. */
  opacity: number;
}

/**
 * 등급별 선 모양 (DESIGN §3, N4 — 색에만 기대지 않는다).
 * ① 공사 중: 주황 실선 · ② 확정 계획: 연한 주황 파선 · ③ 구상: 연한 주황 점선, 더 옅게.
 * 실선·파선("8 7")은 시안 값이다. 점선 간격("2 7")과 구상의 불투명도 0.7 은 시안에 없어
 * 뼈대에서 정한 값이다 — 화면 확인 때 고칠 수 있다.
 */
export const TIER_STYLE: Readonly<Record<Tier, TierLineStyle>> = {
  1: { color: COLORS.amber, dashArray: null, opacity: 1 },
  2: { color: COLORS.amberPale, dashArray: "8 7", opacity: 1 },
  3: { color: COLORS.amberPale, dashArray: "2 7", opacity: 0.7 },
};

/** 선 굵기·불투명도 (DESIGN §3 · 시안). */
export const LINE_STYLE = {
  /** 고른 노선 */
  selectedWeight: 7,
  selectedCasingWeight: 12,
  /** 고르지 않은 신규 노선 */
  unselectedWeight: 2.5,
  unselectedCasingWeight: 5,
  unselectedOpacity: 0.5,
  /** 기존 노선 — 배경 역할 */
  existingWeight: 1.6,
  existingOpacity: 0.5,
  otherRailWeight: 1,
  otherRailOpacity: 0.35,
  riverWeight: 12,
} as const;

/** 변경 표식의 색 (F19, DESIGN §6) — 새 구간은 민트, 바뀐 구간은 하늘색. globals.css 의 --new · --chg 와 같다. */
export const CHANGE_COLORS = {
  new: { halo: "#4fe3c1", on: "#05241d" },
  changed: { halo: "#8fc2ff", on: "#071a2e" },
} as const;

/** 강조선(번짐)의 굵기와 불투명도 — 등급 선 밑에 깐다. 선 모양(실선·파선·점선)은 등급 그대로 둔다. */
export const CHANGE_HALO = { weight: 9, opacity: 0.2, selectedOpacity: 0.5 } as const;
