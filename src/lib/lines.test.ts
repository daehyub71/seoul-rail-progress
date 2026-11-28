import { describe, expect, it } from "vitest";

import {
  STAGES,
  compareTargetOpen,
  defaultLineId,
  filterByYear,
  flattenSections,
  formatAsOf,
  formatTargetOpen,
  hasGeometry,
  parseLinesDoc,
  parseTargetOpen,
  passesYear,
  sectionIdsOfFeature,
  sectionsOfLine,
  sortByTargetOpen,
  stageName,
  targetYear,
  tierName,
  tierOf,
  yearRange,
} from "./lines";
import { TEST_LINES, makeSection } from "./testdata";
import type { LinesDoc } from "./types";

const DOC: LinesDoc = { as_of: "2026-11-28", note: "", lines: TEST_LINES };
const ids = (list: { section: { id: string } }[]) => list.map((f) => f.section.id);

describe("tierOf", () => {
  it("5·6단계는 공사 중(1)", () => {
    expect(tierOf(5)).toBe(1);
    expect(tierOf(6)).toBe(1);
  });
  it("3·4단계는 확정 계획(2)", () => {
    expect(tierOf(3)).toBe(2);
    expect(tierOf(4)).toBe(2);
  });
  it("1·2단계는 구상(3)", () => {
    expect(tierOf(1)).toBe(3);
    expect(tierOf(2)).toBe(3);
  });
  it("7단계는 개통", () => {
    expect(tierOf(7)).toBe("open");
  });
});

describe("이름", () => {
  it("등급 이름", () => {
    expect(tierName(1)).toBe("공사 중");
    expect(tierName(2)).toBe("확정 계획");
    expect(tierName(3)).toBe("구상");
    expect(tierName("open")).toBe("개통");
  });
  it("단계 이름은 SPEC §1.1 표와 같다", () => {
    expect(STAGES.map(stageName)).toEqual([
      "계획 반영",
      "예타",
      "기본계획 고시",
      "설계",
      "착공·공사",
      "시운전",
      "개통",
    ]);
  });
});

describe("flattenSections", () => {
  it("노선 순서·구간 순서를 지키며 펼치고 등급을 붙인다", () => {
    const flat = flattenSections(DOC.lines);
    expect(ids(flat)).toEqual(["garam-1", "garam-2", "garam-3", "naru-1", "naru-2", "maru-1"]);
    expect(flat[0]).toMatchObject({ lineId: "garam", lineName: "가람선", tier: 1 });
    expect(flat[1].tier).toBe(2);
    expect(flat[2].tier).toBe(3);
    expect(flat[0].section).toBe(DOC.lines[0].sections[0]);
  });
});

describe("개통 목표 읽기", () => {
  it("연도만", () => {
    expect(parseTargetOpen("2028")).toEqual({ year: 2028, month: null });
  });
  it("연·월", () => {
    expect(parseTargetOpen("2028-07")).toEqual({ year: 2028, month: 7 });
  });
  it("미정·모르는 꼴은 null", () => {
    expect(parseTargetOpen(null)).toBeNull();
    expect(parseTargetOpen("2028년")).toBeNull();
    expect(parseTargetOpen("2028-13")).toBeNull();
    expect(parseTargetOpen("")).toBeNull();
  });
  it("targetYear", () => {
    expect(targetYear("2031-12")).toBe(2031);
    expect(targetYear(null)).toBeNull();
  });
});

describe("formatTargetOpen", () => {
  it("연도만이면 그대로", () => {
    expect(formatTargetOpen("2028")).toBe("2028");
  });
  it("연·월이면 한국어로", () => {
    expect(formatTargetOpen("2028-12")).toBe("2028년 12월");
    expect(formatTargetOpen("2028-07")).toBe("2028년 7월");
  });
  it("null 은 미정", () => {
    expect(formatTargetOpen(null)).toBe("미정");
  });
});

describe("formatAsOf", () => {
  it("연·월·일", () => {
    expect(formatAsOf("2026-07-21")).toBe("2026년 7월 21일");
  });
  it("연·월", () => {
    expect(formatAsOf("2026-09")).toBe("2026년 9월");
  });
  it("모르는 꼴은 그대로", () => {
    expect(formatAsOf("기준일 없음")).toBe("기준일 없음");
  });
});

describe("개통 목표 정렬", () => {
  it("이른 것이 앞, 미정은 맨 뒤", () => {
    expect(compareTargetOpen("2027", "2028")).toBeLessThan(0);
    expect(compareTargetOpen("2028", null)).toBeLessThan(0);
    expect(compareTargetOpen(null, "2040")).toBeGreaterThan(0);
    expect(compareTargetOpen(null, null)).toBe(0);
  });
  it("같은 해에서는 월이 적힌 것이 연도만 적힌 것보다 앞", () => {
    expect(compareTargetOpen("2028-12", "2028")).toBeLessThan(0);
    expect(compareTargetOpen("2028-07", "2028-12")).toBeLessThan(0);
    expect(compareTargetOpen("2028", "2028")).toBe(0);
  });
  it("sortByTargetOpen — 원본을 바꾸지 않고, 같은 값은 원래 순서를 지킨다", () => {
    const flat = flattenSections(DOC.lines);
    const before = ids(flat);
    const sorted = sortByTargetOpen(flat);
    expect(ids(sorted)).toEqual(["naru-1", "garam-1", "garam-2", "garam-3", "naru-2", "maru-1"]);
    expect(ids(flat)).toEqual(before);
  });
  it("sectionsOfLine — 한 노선의 구간을 개통 목표 순으로", () => {
    const line = {
      ...DOC.lines[0],
      sections: [makeSection("a", 1, null), makeSection("b", 5, "2030"), makeSection("c", 5, "2027-11")],
    };
    expect(sectionsOfLine(line).map((s) => s.id)).toEqual(["c", "b", "a"]);
  });
});

describe("연도 필터", () => {
  it("상한이 없으면 날짜 있는 구간은 모두 통과", () => {
    expect(passesYear("2040", null, false)).toBe(true);
  });
  it("상한 연도 이하만 통과 (그 해 포함)", () => {
    expect(passesYear("2028-12", 2028, true)).toBe(true);
    expect(passesYear("2028", 2028, true)).toBe(true);
    expect(passesYear("2029", 2028, true)).toBe(false);
  });
  it("미정은 '미정 포함'일 때만 통과 — 상한과 무관", () => {
    expect(passesYear(null, 2028, true)).toBe(true);
    expect(passesYear(null, 2028, false)).toBe(false);
    expect(passesYear(null, null, false)).toBe(false);
  });
  it("filterByYear", () => {
    const flat = flattenSections(DOC.lines);
    expect(ids(filterByYear(flat, 2028, false))).toEqual(["garam-1", "naru-1"]);
    expect(ids(filterByYear(flat, 2028, true))).toEqual([
      "garam-1",
      "garam-3",
      "naru-1",
      "naru-2",
      "maru-1",
    ]);
    expect(filterByYear(flat, null, true)).toHaveLength(6);
  });
  it("yearRange — 개통 목표 연도의 최소·최대, 하나도 없으면 null", () => {
    expect(yearRange(flattenSections(DOC.lines))).toEqual({ min: 2027, max: 2031 });
    expect(yearRange(flattenSections([DOC.lines[2]]))).toBeNull();
  });
});

describe("선형", () => {
  it("hasGeometry — none 만 거짓", () => {
    expect(hasGeometry(makeSection("x", 5, null, { geometry_kind: "osm" }))).toBe(true);
    expect(hasGeometry(makeSection("x", 5, null, { geometry_kind: "osm-line" }))).toBe(true);
    expect(hasGeometry(makeSection("x", 5, null))).toBe(false);
  });
  it("sectionIdsOfFeature — 구간 하나짜리와 공유 선형", () => {
    expect(
      sectionIdsOfFeature({ geometry_kind: "osm", line_id: "garam", section_id: "garam-1" }),
    ).toEqual(["garam-1"]);
    expect(
      sectionIdsOfFeature({
        geometry_kind: "osm-line",
        line_id: "naru",
        section_id: null,
        section_ids: ["naru-1", "naru-2"],
      }),
    ).toEqual(["naru-1", "naru-2"]);
  });
});

describe("parseLinesDoc", () => {
  const raw = () => JSON.parse(JSON.stringify(DOC)) as { lines: { sections: Record<string, unknown>[] }[] };

  it("올바른 문서는 그대로 돌려준다", () => {
    expect(parseLinesDoc(raw())).toEqual(DOC);
  });
  it("객체가 아니면 오류", () => {
    expect(() => parseLinesDoc(null)).toThrow();
    expect(() => parseLinesDoc({ as_of: "2026-11-28" })).toThrow(/lines/);
  });
  it("단계가 1~7 이 아니면 오류 — 구간 id 를 알려 준다", () => {
    const doc = raw();
    doc.lines[0].sections[0].stage = 8;
    expect(() => parseLinesDoc(doc)).toThrow(/garam-1.*stage/);
  });
  it("출처가 없으면 오류 (N2)", () => {
    const doc = raw();
    doc.lines[0].sections[1].sources = [];
    expect(() => parseLinesDoc(doc)).toThrow(/garam-2.*sources/);
  });
  it("기준일이 없으면 오류 (N2)", () => {
    const doc = raw();
    delete doc.lines[0].sections[0].as_of;
    expect(() => parseLinesDoc(doc)).toThrow(/garam-1.*as_of/);
  });
  it("개통 목표가 YYYY·YYYY-MM·null 이 아니면 오류", () => {
    const doc = raw();
    doc.lines[0].sections[0].target_open = "2028년 말";
    expect(() => parseLinesDoc(doc)).toThrow(/garam-1.*target_open/);
  });
  it("모르는 geometry_kind 는 오류", () => {
    const doc = raw();
    doc.lines[0].sections[0].geometry_kind = "guess";
    expect(() => parseLinesDoc(doc)).toThrow(/garam-1.*geometry_kind/);
  });
  it("구간 id 가 겹치면 오류", () => {
    const doc = raw();
    doc.lines[1].sections[0].id = "garam-1";
    expect(() => parseLinesDoc(doc)).toThrow(/garam-1/);
  });
  it("공정률 같은 퍼센트 키가 있으면 오류 (공정률은 싣지 않는다)", () => {
    const doc = raw();
    doc.lines[0].sections[0].progress = 42;
    expect(() => parseLinesDoc(doc)).toThrow(/garam-1.*progress/);
  });
});

describe("defaultLineId", () => {
  it("바라는 노선이 있으면 그 노선", () => {
    expect(defaultLineId(TEST_LINES, "maru")).toBe("maru");
  });

  it("바라는 노선이 없으면 공사 중 구간이 있는 첫 노선", () => {
    expect(defaultLineId(TEST_LINES, "sinansan")).toBe("garam");
    expect(defaultLineId(TEST_LINES.slice(1), "sinansan")).toBe("naru");
  });

  it("공사 중 노선도 없으면 고르지 않는다", () => {
    expect(defaultLineId(TEST_LINES.slice(2), "sinansan")).toBeNull();
    expect(defaultLineId([], "sinansan")).toBeNull();
  });
});

describe("geometry_kind osm-partial · point (선형 일부 · 역 하나짜리 구간)", () => {
  it("hasGeometry: 선형 일부(osm-partial)와 역 표식(point)은 그릴 것이 있다", () => {
    expect(hasGeometry(makeSection("p-1", 5, null, { geometry_kind: "osm-partial", osm_name: "가" }))).toBe(true);
    expect(hasGeometry(makeSection("p-2", 5, null, { geometry_kind: "point" }))).toBe(true);
    expect(hasGeometry(makeSection("p-3", 5, null))).toBe(false);
  });

  it("parseLinesDoc: 두 종류를 받아들인다", () => {
    const doc = {
      as_of: "2026-11-28",
      note: "",
      lines: [
        {
          id: "pl",
          name: "부분선",
          videos: [],
          sections: [
            makeSection("pl-1", 5, "2028", { geometry_kind: "osm-partial", osm_name: "부분선" }),
            makeSection("pl-2", 5, null, { geometry_kind: "point" }),
          ],
        },
      ],
    };
    expect(() => parseLinesDoc(doc)).not.toThrow();
  });

  it("sectionIdsOfFeature: 점 표식은 구간 id 하나", () => {
    expect(sectionIdsOfFeature({ geometry_kind: "point", line_id: "pl", section_id: "pl-2" })).toEqual(["pl-2"]);
  });
});
