import { describe, expect, it } from "vitest";

import { existingLineColor } from "./colors";
import {
  boundsOfNodes,
  dotColorOf,
  fitPadding,
  fitViewBox,
  initialViewBox,
  legPoints,
  midpointOf,
  panView,
  sectionPolyline,
  toSvgPath,
  zoomView,
} from "./schematic";
import type { SchematicNode } from "./types";

function node(id: string, gx: number, gy: number): SchematicNode {
  return { id, label: id, gx, gy, kind: "end", lines: [], outside: false };
}

describe("legPoints — 45도 규칙 (프로토타입 leg)", () => {
  it("대각선 한 번 뒤 직선으로 잇는다", () => {
    expect(legPoints({ gx: 0, gy: 0 }, { gx: 3, gy: 1 })).toEqual([
      { gx: 1, gy: 1 },
      { gx: 3, gy: 1 },
    ]);
  });

  it("한 축으로만 가면 바로 끝점 하나다", () => {
    expect(legPoints({ gx: 0, gy: 0 }, { gx: 0, gy: 5 })).toEqual([{ gx: 0, gy: 5 }]);
  });

  it("대각선만으로 닿으면 끝점 하나다", () => {
    expect(legPoints({ gx: 0, gy: 0 }, { gx: 2, gy: 2 })).toEqual([{ gx: 2, gy: 2 }]);
  });

  it("음의 방향도 같은 규칙을 쓴다", () => {
    expect(legPoints({ gx: 4, gy: 0 }, { gx: 0, gy: -1 })).toEqual([
      { gx: 3, gy: -1 },
      { gx: 0, gy: -1 },
    ]);
  });
});

describe("sectionPolyline", () => {
  const nodes = new Map<string, SchematicNode>([
    ["가", node("가", 0, 0)],
    ["나", node("나", 4, 0)],
    ["다", node("다", 4, 4)],
  ]);

  it("역 순서대로 이은 격자 점들을 돌려준다", () => {
    expect(sectionPolyline(["가", "나", "다"], nodes)).toEqual([
      { gx: 0, gy: 0 },
      { gx: 4, gy: 0 },
      { gx: 4, gy: 4 },
    ]);
  });

  it("역 하나짜리 구간은 그 역의 점 하나다", () => {
    expect(sectionPolyline(["다"], nodes)).toEqual([{ gx: 4, gy: 4 }]);
  });

  it("없는 역 id 가 있으면 빈 배열이다 (그리지 않는다)", () => {
    expect(sectionPolyline(["가", "없음"], nodes)).toEqual([]);
  });
});

describe("toSvgPath", () => {
  it("격자 점을 격자 크기만큼 늘려 M·L 명령으로 쓴다", () => {
    expect(toSvgPath([{ gx: 0, gy: 0 }, { gx: 4, gy: 0 }], 30)).toBe("M0 0 L120 0");
  });

  it("점이 없으면 빈 문자열이다", () => {
    expect(toSvgPath([], 30)).toBe("");
  });
});

describe("midpointOf — 개통 목표 연도 표식의 자리", () => {
  it("가운데 꼭짓점과 그 앞 꼭짓점의 평균이다 (프로토타입과 같다)", () => {
    expect(midpointOf([{ gx: 0, gy: 0 }, { gx: 4, gy: 0 }, { gx: 4, gy: 4 }])).toEqual({ gx: 2, gy: 0 });
  });

  it("점 하나면 그 점이다", () => {
    expect(midpointOf([{ gx: 3, gy: 7 }])).toEqual({ gx: 3, gy: 7 });
  });

  it("점이 없으면 null", () => {
    expect(midpointOf([])).toBeNull();
  });
});

describe("initialViewBox", () => {
  it("격자 상자에 한 칸씩 여백을 더해 격자 크기로 늘린다", () => {
    expect(initialViewBox([-2, -1, 3, 4], 30)).toEqual({ x: -90, y: -60, w: 210, h: 210 });
  });
});

describe("zoomView / panView — 프로토타입의 휠·드래그 계산", () => {
  const view = { x: 0, y: 0, w: 100, h: 100 };

  it("확대는 가리킨 점을 고정한 채 크기를 줄인다", () => {
    expect(zoomView(view, { x: 50, y: 50 }, 0.5)).toEqual({ x: 25, y: 25, w: 50, h: 50 });
  });

  it("끌면 화면 픽셀을 viewBox 단위로 바꿔 반대로 움직인다", () => {
    // 화면 200px 가 viewBox 100 단위 → 1px = 0.5 단위
    expect(panView(view, 20, 10, 200, 200)).toEqual({ x: -10, y: -5, w: 100, h: 100 });
  });

  it("화면 크기가 0이면 그대로 둔다", () => {
    expect(panView(view, 20, 10, 0, 0)).toEqual(view);
  });
});

describe("boundsOfNodes", () => {
  it("점들의 격자 상자를 돌려준다", () => {
    expect(boundsOfNodes([{ gx: 0, gy: 0 }, { gx: 4, gy: -2 }, { gx: 3, gy: 5 }])).toEqual({
      minGx: 0,
      minGy: -2,
      maxGx: 4,
      maxGy: 5,
    });
  });

  it("점이 없으면 null", () => {
    expect(boundsOfNodes([])).toBeNull();
  });
});

describe("fitViewBox — 빈 자리 안에 맞춘다", () => {
  const none = { left: 0, right: 0, top: 0, bottom: 0 };

  it("최소 12칸을 가운데에 두고 빈 자리 가운데에 맞춘다", () => {
    const bounds = { minGx: 0, minGy: 0, maxGx: 0, maxGy: 0 };
    expect(fitViewBox(bounds, { width: 800, height: 600 }, none, 30, { marginCells: 0, minSpanCells: 12 })).toEqual({
      x: -240,
      y: -180,
      w: 480,
      h: 360,
    });
  });

  it("왼쪽 여백만큼 내용의 가운데를 오른쪽으로 민다", () => {
    const bounds = { minGx: 0, minGy: 0, maxGx: 0, maxGy: 0 };
    const pad = { left: 100, right: 0, top: 0, bottom: 0 };
    expect(fitViewBox(bounds, { width: 800, height: 600 }, pad, 30, { marginCells: 0, minSpanCells: 12 })).toEqual({
      x: -270,
      y: -180,
      w: 480,
      h: 360,
    });
  });

  it("바깥 여백(칸 수)을 더한다", () => {
    const bounds = { minGx: 0, minGy: 0, maxGx: 20, maxGy: 0 };
    expect(fitViewBox(bounds, { width: 720, height: 720 }, none, 30, { marginCells: 2, minSpanCells: 0 })).toEqual({
      x: -60,
      y: -360,
      w: 720,
      h: 720,
    });
  });

  it("화면 크기를 모르면(0) 칸 상자 그대로 돌려준다", () => {
    const bounds = { minGx: 0, minGy: 0, maxGx: 0, maxGy: 0 };
    expect(fitViewBox(bounds, { width: 0, height: 0 }, none, 30, { marginCells: 0, minSpanCells: 12 })).toEqual({
      x: -180,
      y: -180,
      w: 360,
      h: 360,
    });
  });
});

describe("fitPadding — 빈 자리(px)", () => {
  it("넓은 화면: 왼쪽 패널 270, 오른쪽은 구간 상세가 열리면 370", () => {
    expect(fitPadding({ narrow: false, detailOpen: false, height: 900 })).toEqual({ left: 270, right: 24, top: 60, bottom: 90 });
    expect(fitPadding({ narrow: false, detailOpen: true, height: 900 })).toEqual({ left: 270, right: 370, top: 60, bottom: 90 });
  });

  it("좁은 화면: 위 100·좌우 12, 아래는 상세 판이 열리면 판 높이(55%) + 8", () => {
    expect(fitPadding({ narrow: true, detailOpen: false, height: 700 })).toEqual({ left: 12, right: 12, top: 100, bottom: 90 });
    expect(fitPadding({ narrow: true, detailOpen: true, height: 700 })).toEqual({ left: 12, right: 12, top: 100, bottom: 393 });
  });
});

describe("dotColorOf — 만나는 노선 점의 색", () => {
  it("운영 역 표기를 기존 노선 이름으로 바꾼 색을 쓴다", () => {
    expect(dotColorOf("2호선")).toBe(existingLineColor("2호선"));
    expect(dotColorOf("우이신설선")).toBe(existingLineColor("경전철"));
    expect(dotColorOf("신림선")).toBe(existingLineColor("경전철"));
  });
});

