import { describe, expect, it } from "vitest";

import {
  COLORS,
  EXISTING_LINE_COLORS,
  LINE_STYLE,
  OTHER_RAIL_NAME,
  TIER_STYLE,
  existingLineColor,
  existingLineNameOf,
} from "./colors";

describe("운영 노선 색", () => {
  it("시안 EXISTING 표의 색과 같다", () => {
    expect(existingLineColor("1호선")).toBe("#2C6FCF");
    expect(existingLineColor("2호선")).toBe("#00A84D");
    expect(existingLineColor("신분당선")).toBe("#D4003B");
    expect(existingLineColor("GTX-A")).toBe("#B07AA8");
    expect(existingLineColor("경전철")).toBe("#9BB83A");
  });
  it("기타 철도와 모르는 이름은 회색", () => {
    expect(existingLineColor(OTHER_RAIL_NAME)).toBe("#56617A");
    expect(existingLineColor("없는 노선")).toBe("#56617A");
  });
  it("색 값은 모두 #RRGGBB", () => {
    for (const color of Object.values(EXISTING_LINE_COLORS)) expect(color).toMatch(/^#[0-9A-F]{6}$/);
  });
});

describe("existingLineNameOf — 운영 역 CSV 표기 → 화면의 기존 노선 이름", () => {
  it("이미 화면 이름이면 그대로", () => {
    expect(existingLineNameOf("2호선")).toBe("2호선");
    expect(existingLineNameOf("서해선")).toBe("서해선");
  });
  it("선구 이름은 운행 계통으로", () => {
    expect(existingLineNameOf("경부선")).toBe("1호선");
    expect(existingLineNameOf("경원선")).toBe("1호선");
    expect(existingLineNameOf("과천선")).toBe("4호선");
    expect(existingLineNameOf("안산선")).toBe("4호선");
    expect(existingLineNameOf("분당선")).toBe("수인분당선");
    expect(existingLineNameOf("수인선")).toBe("수인분당선");
    expect(existingLineNameOf("경의선")).toBe("경의중앙선");
    expect(existingLineNameOf("중앙선")).toBe("경의중앙선");
  });
  it("CSV 고유 표기", () => {
    expect(existingLineNameOf("9호선2~3단계")).toBe("9호선");
    expect(existingLineNameOf("공항철도 1호선")).toBe("공항철도");
  });
  it("모르는 이름은 null — 지어내지 않는다", () => {
    expect(existingLineNameOf("없는 노선")).toBeNull();
  });
});

describe("DESIGN §3 상수", () => {
  it("바탕·한강·강조색", () => {
    expect(COLORS.map).toBe("#0E1116");
    expect(COLORS.river).toBe("#152238");
    expect(COLORS.amber).toBe("#F5A524");
    expect(COLORS.amberPale).toBe("#FFDFA0");
  });
  it("등급은 선 모양으로도 구분된다 (N4) — 실선·파선·점선이 서로 다르다", () => {
    expect(TIER_STYLE[1].dashArray).toBeNull();
    expect(TIER_STYLE[2].dashArray).not.toBeNull();
    expect(TIER_STYLE[3].dashArray).not.toBeNull();
    expect(TIER_STYLE[2].dashArray).not.toBe(TIER_STYLE[3].dashArray);
    expect(TIER_STYLE[1].color).toBe(COLORS.amber);
    expect(TIER_STYLE[2].color).toBe(COLORS.amberPale);
    expect(TIER_STYLE[3].opacity).toBeLessThan(TIER_STYLE[2].opacity);
  });
  it("고른 노선 굵기 7 · 나머지 2.5 · 기존 노선 1.6 / 0.5", () => {
    expect(LINE_STYLE.selectedWeight).toBe(7);
    expect(LINE_STYLE.unselectedWeight).toBe(2.5);
    expect(LINE_STYLE.existingWeight).toBe(1.6);
    expect(LINE_STYLE.existingOpacity).toBe(0.5);
  });

  it("우이신설선·신림선은 경전철 묶음으로 본다", () => {
    expect(existingLineNameOf("우이신설선")).toBe("경전철");
    expect(existingLineNameOf("신림선")).toBe("경전철");
  });
});
