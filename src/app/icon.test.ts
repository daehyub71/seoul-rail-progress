/** 브라우저 탭 아이콘(src/app/icon.svg) — 어두운 바탕에 주황 원, 색은 디자인 토큰과 같다. */
import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { COLORS } from "@/lib/colors";

const svg = readFileSync(path.join(process.cwd(), "src", "app", "icon.svg"), "utf8");

describe("탭 아이콘 icon.svg", () => {
  it("어두운 바탕 위에 주황 원을 그린다", () => {
    expect(svg).toContain(`fill="${COLORS.bg}"`);
    expect(svg).toMatch(new RegExp(`<circle[^>]*fill="${COLORS.amber}"`));
  });
});
