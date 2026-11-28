/**
 * 도식 노선도의 순수 계산 — 격자 경로, SVG 경로 문자열, 연도 표식 자리, 보기 상자(viewBox).
 * 화면(SchematicView)은 여기 결과를 그릴 뿐이다. 프로토타입 docs/mockups/schematic-ui.tpl.html 의 leg() 를 옮겼다.
 */
import { existingLineColor, existingLineNameOf } from "./colors";
import type { SchematicNode } from "./types";

/** 격자 좌표. 단위는 격자 칸이다. */
export interface GridPoint {
  gx: number;
  gy: number;
}

/** SVG viewBox 값 (사용자 단위). */
export interface ViewBox {
  x: number;
  y: number;
  w: number;
  h: number;
}

/**
 * 두 칸 사이를 45도 대각선 한 번과 직선 하나로 잇는다. 시작점(a)은 빼고, 끝점(b)은 넣어 돌려준다.
 * 가로·세로·대각선 중 하나로만 닿으면 끝점 하나만 돌려준다.
 */
export function legPoints(a: GridPoint, b: GridPoint): GridPoint[] {
  const dx = b.gx - a.gx;
  const dy = b.gy - a.gy;
  const d = Math.min(Math.abs(dx), Math.abs(dy));
  const mx = a.gx + Math.sign(dx) * d;
  const my = a.gy + Math.sign(dy) * d;
  if (d > 0 && (mx !== b.gx || my !== b.gy)) return [{ gx: mx, gy: my }, { gx: b.gx, gy: b.gy }];
  return [{ gx: b.gx, gy: b.gy }];
}

/**
 * 구간의 역 id 목록을 격자 점들로 바꾼다. 역 하나짜리면 그 역의 점 하나다.
 * 모르는 역 id 가 하나라도 있으면 빈 배열 — 그 구간은 그리지 않는다.
 */
export function sectionPolyline(path: readonly string[], nodesById: ReadonlyMap<string, SchematicNode>): GridPoint[] {
  const nodes = path.map((id) => nodesById.get(id));
  if (nodes.length === 0 || nodes.some((node) => node === undefined)) return [];
  const [first, ...rest] = nodes as SchematicNode[];
  const points: GridPoint[] = [{ gx: first.gx, gy: first.gy }];
  let prev: GridPoint = first;
  for (const node of rest) {
    points.push(...legPoints(prev, node));
    prev = node;
  }
  return points;
}

/** 격자 점들을 SVG 경로 문자열로. 격자 한 칸은 `grid` 사용자 단위다. */
export function toSvgPath(points: readonly GridPoint[], grid: number): string {
  return points.map((p, i) => `${i === 0 ? "M" : "L"}${p.gx * grid} ${p.gy * grid}`).join(" ");
}

/**
 * 연도 표식을 놓을 자리 — 가운데 꼭짓점과 그 앞 꼭짓점의 평균(프로토타입과 같다).
 * 점이 하나면 그 점, 없으면 null.
 */
export function midpointOf(points: readonly GridPoint[]): GridPoint | null {
  if (points.length === 0) return null;
  const mid = Math.floor(points.length / 2);
  const before = points[Math.max(0, mid - 1)];
  const at = points[mid];
  return { gx: (at.gx + before.gx) / 2, gy: (at.gy + before.gy) / 2 };
}

/** 처음 보기 상자 — 격자 상자에 한 칸씩 여백을 둔다. */
export function initialViewBox(box: readonly [number, number, number, number], grid: number): ViewBox {
  const [minGx, minGy, maxGx, maxGy] = box;
  return {
    x: (minGx - 1) * grid,
    y: (minGy - 1) * grid,
    w: (maxGx - minGx + 2) * grid,
    h: (maxGy - minGy + 2) * grid,
  };
}

/** 가리킨 점(viewBox 단위)을 고정한 채 `factor` 배 확대(작은 값)·축소(큰 값)한다. */
export function zoomView(view: ViewBox, focus: { x: number; y: number }, factor: number): ViewBox {
  return {
    x: focus.x - (focus.x - view.x) * factor,
    y: focus.y - (focus.y - view.y) * factor,
    w: view.w * factor,
    h: view.h * factor,
  };
}

/** 화면 픽셀만큼 끌면 viewBox 가 반대로 움직인다. 화면 크기가 0이면 그대로 둔다. */
export function panView(view: ViewBox, dxPx: number, dyPx: number, rectW: number, rectH: number): ViewBox {
  if (rectW <= 0 || rectH <= 0) return view;
  const scale = Math.max(view.w / rectW, view.h / rectH);
  return { ...view, x: view.x - dxPx * scale, y: view.y - dyPx * scale };
}

/** 격자 상자 (칸 단위, 끝 포함). */
export interface GridBounds {
  minGx: number;
  minGy: number;
  maxGx: number;
  maxGy: number;
}

/** 빈 자리 여백(화면 px). 패널이 덮는 쪽에 크게 둔다. */
export interface FitPadding {
  left: number;
  right: number;
  top: number;
  bottom: number;
}

/** 화면 크기(px). */
export interface ScreenSize {
  width: number;
  height: number;
}

/** 점들을 둘러싼 격자 상자. 점이 없으면 null. */
export function boundsOfNodes(points: readonly GridPoint[]): GridBounds | null {
  if (points.length === 0) return null;
  return {
    minGx: Math.min(...points.map((p) => p.gx)),
    minGy: Math.min(...points.map((p) => p.gy)),
    maxGx: Math.max(...points.map((p) => p.gx)),
    maxGy: Math.max(...points.map((p) => p.gy)),
  };
}

/** 한 축의 범위: 양쪽에 여백 칸을 더하고, 최소 칸 수보다 좁으면 가운데를 기준으로 넓힌다. */
function spanOf(lo: number, hi: number, marginCells: number, minSpanCells: number): [number, number] {
  let a = lo - marginCells;
  let b = hi + marginCells;
  if (b - a < minSpanCells) {
    const center = (a + b) / 2;
    a = center - minSpanCells / 2;
    b = center + minSpanCells / 2;
  }
  return [a, b];
}

/**
 * 격자 상자를 빈 자리(padding 을 뺀 화면) 안에 가득 맞추는 보기 상자.
 * 내용의 가운데가 빈 자리의 가운데에 오고, 화면 크기가 0이면 칸 상자를 그대로 돌려준다.
 */
export function fitViewBox(
  bounds: GridBounds,
  size: ScreenSize,
  padding: FitPadding,
  grid: number,
  options: { marginCells: number; minSpanCells: number },
): ViewBox {
  const [x0, x1] = spanOf(bounds.minGx, bounds.maxGx, options.marginCells, options.minSpanCells);
  const [y0, y1] = spanOf(bounds.minGy, bounds.maxGy, options.marginCells, options.minSpanCells);
  const contentW = (x1 - x0) * grid;
  const contentH = (y1 - y0) * grid;
  if (size.width <= 0 || size.height <= 0) return { x: x0 * grid, y: y0 * grid, w: contentW, h: contentH };
  const freeW = Math.max(1, size.width - padding.left - padding.right);
  const freeH = Math.max(1, size.height - padding.top - padding.bottom);
  // 사용자 단위 / 화면 px — 내용이 빈 자리에 들어가는 가장 큰 값
  const unitsPerPx = Math.max(contentW / freeW, contentH / freeH);
  const centerX = ((x0 + x1) / 2) * grid;
  const centerY = ((y0 + y1) / 2) * grid;
  const freeCenterX = padding.left + freeW / 2;
  const freeCenterY = padding.top + freeH / 2;
  return {
    x: centerX - freeCenterX * unitsPerPx,
    y: centerY - freeCenterY * unitsPerPx,
    w: size.width * unitsPerPx,
    h: size.height * unitsPerPx,
  };
}

/**
 * 화면에 따른 빈 자리 여백. 넓은 화면은 왼쪽 표시 설정(270)과 오른쪽 구간 상세(370)를 피하고,
 * 좁은 화면은 위 제목 줄(100)을 두고 구간 상세 판이 열리면 그 높이(55%)를 아래에서 뺀다.
 */
export function fitPadding(input: { narrow: boolean; detailOpen: boolean; height: number }): FitPadding {
  if (input.narrow) {
    return {
      left: 12,
      right: 12,
      top: 100,
      bottom: input.detailOpen ? Math.round(input.height * 0.55) + 8 : 90,
    };
  }
  return { left: 270, right: input.detailOpen ? 370 : 24, top: 60, bottom: 90 };
}

/** 만나는 노선 점의 색. 운영 역 표기를 기존 노선 이름으로 바꾼 뒤 색을 고른다(신림선·우이신설선은 경전철). */
export function dotColorOf(csvName: string): string {
  return existingLineColor(existingLineNameOf(csvName) ?? csvName);
}

