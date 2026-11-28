import { describe, expect, it } from "vitest";

import { parseNewsDoc } from "./news";

const GOOD = {
  title: "동북선 착공 소식",
  url: "https://example.com/news/1",
  publisher: "서울신문",
  published: "2026-11-27",
  collected: "2026-11-28",
};

describe("parseNewsDoc — 매일 자동으로 모은 파일을 검사한다", () => {
  it("올바른 항목은 그대로 남긴다", () => {
    const doc = parseNewsDoc({ updated: "2026-11-28", lines: { dongbuk: [GOOD] } });
    expect(doc).toEqual({ updated: "2026-11-28", lines: { dongbuk: [GOOD] } });
  });

  it("http·https 가 아닌 주소 항목은 버린다", () => {
    const bad = { ...GOOD, url: "javascript:alert(1)" };
    const doc = parseNewsDoc({ updated: "2026-11-28", lines: { dongbuk: [bad, GOOD] } });
    expect(doc.lines.dongbuk).toEqual([GOOD]);
  });

  it("주소를 읽지 못하는 항목(깨진 문자열)은 버린다", () => {
    const doc = parseNewsDoc({ updated: "", lines: { dongbuk: [{ ...GOOD, url: "not a url" }] } });
    expect(doc.lines.dongbuk).toEqual([]);
  });

  it("제목이 비었거나 게시일이 YYYY-MM-DD 가 아니면 버린다", () => {
    const doc = parseNewsDoc({
      updated: "",
      lines: {
        dongbuk: [
          { ...GOOD, title: "   " },
          { ...GOOD, published: "2026/11/27" },
          { ...GOOD, published: "2026-11" },
        ],
      },
    });
    expect(doc.lines.dongbuk).toEqual([]);
  });

  it("출처 이름이 없으면 빈 문자열로 두고 항목은 남긴다", () => {
    const doc = parseNewsDoc({ updated: "", lines: { dongbuk: [{ ...GOOD, publisher: undefined }] } });
    expect(doc.lines.dongbuk).toEqual([{ ...GOOD, publisher: "" }]);
  });

  it("파일이 없거나 깨졌으면 빈 문서로 돌려주고, 던지지 않는다", () => {
    expect(parseNewsDoc(null)).toEqual({ updated: "", lines: {} });
    expect(parseNewsDoc("문자열")).toEqual({ updated: "", lines: {} });
    expect(parseNewsDoc({ lines: "배열이 아님" })).toEqual({ updated: "", lines: {} });
    expect(parseNewsDoc({ updated: 3, lines: { a: "x" } })).toEqual({ updated: "", lines: { a: [] } });
  });

  it("노선 id 를 그대로 키로 쓰고, __proto__ 같은 이름도 자기 속성으로만 둔다", () => {
    const doc = parseNewsDoc(JSON.parse('{"updated":"","lines":{"__proto__":[]}}'));
    expect(Object.prototype.hasOwnProperty.call(doc.lines, "__proto__")).toBe(true);
    expect(Object.getPrototypeOf(doc.lines)).toBe(Object.prototype);
  });
});
