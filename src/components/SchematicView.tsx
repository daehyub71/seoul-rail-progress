"use client";

/**
 * 도식 노선도 (F10, DESIGN §5). 실제 지도 대신 격자 위 45도 선으로 구간을 보여 준다.
 * 보이는 구간·고른 노선·고른 구간은 실제 지도와 같은 `LayerState` 판정을 쓴다.
 * 선을 누르면 구간을 고른다. 선 모양(실선·파선·점선)은 등급을 뜻한다.
 */
import { useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";

import { CHANGE_MARK_BADGE } from "@/lib/changes";
import { CHANGE_COLORS, CHANGE_HALO } from "@/lib/colors";
import { isSectionVisible, type LayerAction, type LayerState } from "@/lib/layers";
import { formatTargetOpen, stageName, targetYear, undecidedLabel } from "@/lib/lines";
import {
  boundsOfNodes,
  dotColorOf,
  fitPadding,
  fitViewBox,
  initialViewBox,
  midpointOf,
  panView,
  sectionPolyline,
  toSvgPath,
  zoomView,
  type GridPoint,
  type ScreenSize,
  type ViewBox,
} from "@/lib/schematic";
import type { ChangeMark, FlatSection, SchematicDoc, SchematicNode, Tier } from "@/lib/types";

/** 확대·축소 한 번의 배율 (휠 한 칸과 같다 — 프로토타입 1.15). */
const ZOOM_STEP = 1.15;
/** 이 거리(px)를 넘게 움직여야 끌기로 본다. 그 미만은 누르기다. */
const DRAG_SLOP_PX = 3;
/** 노선 하나에 붙이는 만나는 노선 점은 최대 이만큼이다. */
const MAX_DOTS = 5;
/** 이 폭(px) 이하는 좁은 화면으로 본다 (globals.css 의 720px 기준과 같다). */
const NARROW_MAX_PX = 720;
/** 화면 폭을 모를 때 글자·고리 크기를 정하는 기준 폭(px). */
const FALLBACK_WIDTH_PX = 800;

export interface SchematicViewProps {
  schematic: SchematicDoc;
  /** 전 구간(걸러지지 않은 것). 보이는지는 `isSectionVisible` 로 정한다. */
  sections: FlatSection[];
  state: LayerState;
  dispatch: (action: LayerAction) => void;
}

/** 그릴 구간 하나. 역 하나짜리 구간이면 `single` 이다. */
interface DrawnSection {
  sectionId: string;
  flat: FlatSection;
  points: GridPoint[];
  single: boolean;
  dim: boolean;
  selected: boolean;
  path: string;
  /** 경로에 든 역 id. */
  nodeIds: string[];
  label: string;
  /** 변경 표식 (F19). 없으면 null. */
  change: ChangeMark | null;
  /** 수립안(고시 전) 구간이면 true — 변경 표식이 없어도 「수립안」 글자를 단다. */
  draft: boolean;
}

/** 등급 선의 굵기(sch-t1·t2·t3 CSS 와 같다) — 번짐 선은 이 굵기의 약 3배. */
const TIER_STROKE: Record<Tier, number> = { 1: 5, 2: 3.5, 3: 2.5 };

/** 번짐 선 path — 등급 선과 같은 d, 굵기는 등급 선의 약 3배, 누르기 대상이 아니다. */
function haloPathOf(item: DrawnSection) {
  const tier = item.flat.tier === "open" ? 3 : item.flat.tier;
  return (
    <path
      className={`sch-halo${item.dim ? " sch-dim" : ""}`}
      data-change={item.change}
      d={item.path}
      fill="none"
      stroke={item.change ? CHANGE_COLORS[item.change].halo : undefined}
      strokeWidth={TIER_STROKE[tier] * 3}
      strokeLinecap="round"
      opacity={CHANGE_HALO.opacity}
      style={{ pointerEvents: "none" }}
    />
  );
}

function viewBoxAttr(view: ViewBox): string {
  return `${view.x} ${view.y} ${view.w} ${view.h}`;
}

export default function SchematicView({ schematic, sections, state, dispatch }: SchematicViewProps) {
  const grid = schematic.grid;
  const svgRef = useRef<SVGSVGElement>(null);
  const [view, setView] = useState<ViewBox>(() => initialViewBox(schematic.box, grid));
  const [size, setSize] = useState<ScreenSize | null>(null);
  const sizeRef = useRef<ScreenSize | null>(null);
  const drag = useRef<{ x: number; y: number } | null>(null);
  const moved = useRef(false);
  const lineId = state.selectedLineId;
  const detailOpen = state.selectedSectionId !== null;
  // 구간 상세를 여닫을 때는 보기를 옮기지 않는다 — 맞춤 순간의 값만 쓰려고 ref 에 둔다.
  const detailRef = useRef(detailOpen);
  useEffect(() => {
    detailRef.current = detailOpen;
  });

  const nodesById = useMemo(
    () => new Map<string, SchematicNode>(schematic.nodes.map((node) => [node.id, node])),
    [schematic.nodes],
  );
  const flatById = useMemo(() => new Map(sections.map((flat) => [flat.section.id, flat])), [sections]);

  // 보이는 구간만 그린다. 고른 노선의 선은 맨 위에 온다.
  const drawn = useMemo<DrawnSection[]>(() => {
    const items: DrawnSection[] = [];
    for (const item of schematic.sections) {
      const flat = flatById.get(item.section_id);
      if (flat === undefined || !isSectionVisible(state, flat)) continue;
      const points = sectionPolyline(item.path, nodesById);
      if (points.length === 0) continue;
      const onSelectedLine = state.selectedLineId !== null && flat.lineId === state.selectedLineId;
      items.push({
        sectionId: item.section_id,
        flat,
        points,
        single: item.path.length === 1,
        dim: state.selectedLineId !== null && !onSelectedLine,
        selected: state.selectedSectionId === item.section_id,
        path: toSvgPath(points, grid),
        nodeIds: item.path,
        change: flat.change ?? null,
        draft: flat.section.plan_status === "draft",
        label: `${flat.lineName} ${flat.section.from} ~ ${flat.section.to} · ${stageName(flat.section.stage)} · 개통 목표 ${formatTargetOpen(flat.section.target_open)}${flat.section.plan_status === "draft" ? " · 수립안(고시 전)" : ""}`,
      });
    }
    return items.sort((a, b) => Number(a.dim) - Number(b.dim));
  }, [schematic.sections, flatById, state, nodesById, grid]);

  // 그림에 나타날 역과, 고른 노선에 속한 역.
  const drawnNodeIds = new Set(drawn.flatMap((item) => item.nodeIds));
  const selectedNodeIds = new Set(drawn.filter((item) => !item.dim).flatMap((item) => item.nodeIds));
  const hasSelectedLine = lineId !== null;

  // 화면 크기 재기. ResizeObserver 가 없는 환경(jsdom)은 처음 한 번만 잰다.
  useEffect(() => {
    const svg = svgRef.current;
    if (svg === null) return;
    const measure = () => {
      const rect = svg.getBoundingClientRect();
      const next = { width: rect.width, height: rect.height };
      sizeRef.current = next;
      setSize(next);
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(svg);
    return () => observer.disconnect();
  }, []);

  // 고른 노선이 바뀌면(처음 그릴 때 고른 노선이 있으면 그때도) 그 노선에 맞춘다. 고르지 않으면 전체에 맞춘다.
  // 구간 상세를 여닫는 것만으로는 옮기지 않는다.
  const measured = size !== null;
  useEffect(() => {
    const screen = sizeRef.current;
    if (screen === null) return;
    const points: GridPoint[] =
      lineId === null
        ? schematic.nodes
        : schematic.sections
            .filter((item) => item.line_id === lineId)
            .flatMap((item) => item.path)
            .map((id) => nodesById.get(id))
            .filter((node): node is SchematicNode => node !== undefined);
    const bounds = boundsOfNodes(points);
    if (bounds === null) return;
    const padding = fitPadding({
      narrow: screen.width <= NARROW_MAX_PX,
      detailOpen: detailRef.current,
      height: screen.height,
    });
    const options = lineId === null ? { marginCells: 1, minSpanCells: 0 } : { marginCells: 2, minSpanCells: 12 };
    setView(fitViewBox(bounds, screen, padding, grid, options));
  }, [lineId, measured, grid, schematic, nodesById]);

  // 화면 px 하나가 사용자 단위 몇 개인가 — 글자·고리·점 크기를 화면에서 일정하게 두려고 쓴다.
  const pxWidth = size !== null && size.width > 0 ? size.width : FALLBACK_WIDTH_PX;
  const upp = view.w / pxWidth;

  // 휠 확대·축소. React 의 휠 이벤트는 수동 대기라 preventDefault 가 안 먹으므로 직접 단다.
  useEffect(() => {
    const svg = svgRef.current;
    if (svg === null) return;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      const rect = svg.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return;
      const factor = event.deltaY > 0 ? ZOOM_STEP : 1 / ZOOM_STEP;
      setView((prev) => {
        const focus = {
          x: prev.x + ((event.clientX - rect.left) / rect.width) * prev.w,
          y: prev.y + ((event.clientY - rect.top) / rect.height) * prev.h,
        };
        return zoomView(prev, focus, factor);
      });
    };
    svg.addEventListener("wheel", onWheel, { passive: false });
    return () => svg.removeEventListener("wheel", onWheel);
  }, []);

  const zoomByButton = (factor: number) =>
    setView((prev) => zoomView(prev, { x: prev.x + prev.w / 2, y: prev.y + prev.h / 2 }, factor));

  const onPointerDown = (event: ReactPointerEvent<SVGSVGElement>) => {
    drag.current = { x: event.clientX, y: event.clientY };
    moved.current = false;
    event.currentTarget.setPointerCapture?.(event.pointerId);
  };
  const onPointerMove = (event: ReactPointerEvent<SVGSVGElement>) => {
    const last = drag.current;
    const svg = svgRef.current;
    if (last === null || svg === null) return;
    const dx = event.clientX - last.x;
    const dy = event.clientY - last.y;
    if (Math.abs(dx) + Math.abs(dy) > DRAG_SLOP_PX) moved.current = true;
    drag.current = { x: event.clientX, y: event.clientY };
    const rect = svg.getBoundingClientRect();
    setView((prev) => panView(prev, dx, dy, rect.width, rect.height));
  };
  const endDrag = () => {
    drag.current = null;
  };

  // 끌고 나서 놓을 때 선 위에서 놓이면 누르기로 치지 않는다.
  const select = (item: DrawnSection) => {
    if (moved.current) return;
    dispatch({ type: "section/select", lineId: item.flat.lineId, sectionId: item.sectionId });
  };

  return (
    <>
      <svg
        ref={svgRef}
        className="sch-svg"
        role="img"
        aria-label="도식 노선도"
        viewBox={viewBoxAttr(view)}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
      >
        <g>
          {drawn.map((item) => {
            const classes = `sch-sec sch-t${item.flat.tier}${item.dim ? " sch-dim" : ""}${item.selected ? " sch-sel" : ""}`;
            const key = item.sectionId;
            // 변경 번짐 선은 누르는 선보다 앞에 둔다 — 포커스 형제(.sch-hit + .sch-sec)를 깨지 않으려고.
            const halo = item.change === null ? null : haloPathOf(item);
            // 누르는 선(투명 · 16px)을 먼저 두고 보이는 선을 그 다음 형제로 둔다 — 키보드 포커스 표시에 쓴다.
            if (item.single) {
              const point = item.points[0];
              const cx = point.gx * grid;
              const cy = point.gy * grid;
              return (
                <g key={key} data-section-id={key}>
                  {item.change !== null && (
                    <circle
                      className={`sch-halo${item.dim ? " sch-dim" : ""}`}
                      data-change={item.change}
                      cx={cx}
                      cy={cy}
                      r={9 * upp}
                      fill={CHANGE_COLORS[item.change].halo}
                      opacity={CHANGE_HALO.opacity}
                      style={{ pointerEvents: "none" }}
                    />
                  )}
                  <circle
                    className="sch-hit"
                    cx={cx}
                    cy={cy}
                    r={9 * upp}
                    role="button"
                    tabIndex={0}
                    aria-label={item.label}
                    onClick={() => select(item)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        event.preventDefault();
                        dispatch({ type: "section/select", lineId: item.flat.lineId, sectionId: item.sectionId });
                      }
                    }}
                  />
                  <circle className={classes} cx={cx} cy={cy} r={7 * upp} />
                </g>
              );
            }
            return (
              <g key={key} data-section-id={key}>
                {halo}
                <path
                  className="sch-hit"
                  d={item.path}
                  role="button"
                  tabIndex={0}
                  aria-label={item.label}
                  onClick={() => select(item)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      dispatch({ type: "section/select", lineId: item.flat.lineId, sectionId: item.sectionId });
                    }
                  }}
                />
                <path className={classes} d={item.path} />
              </g>
            );
          })}
        </g>

        <g>
          {schematic.nodes
            .filter((node) => drawnNodeIds.has(node.id))
            .map((node) => {
              const onLine = selectedNodeIds.has(node.id);
              const dim = hasSelectedLine && !onLine;
              // 고른 노선이 없으면 끝점 이름만, 고른 노선이 있으면 그 노선에 속한 역 이름만 (다른 끝점은 잡음이라 숨긴다)
              const showLabel = hasSelectedLine ? onLine : node.kind === "end";
              const isEnd = node.kind === "end";
              const count = Math.min(node.lines.length, MAX_DOTS);
              return (
                <g
                  key={node.id}
                  className={`sch-node ${node.kind}${node.undecided ? " sch-undecided" : ""}${dim ? " sch-dim" : ""}`}
                  transform={`translate(${node.gx * grid} ${node.gy * grid})`}
                >
                  <circle
                    className="sch-ring"
                    r={(isEnd ? 5 : 3.2) * upp}
                    style={{ strokeWidth: (isEnd ? 2 : 1.5) * upp }}
                  />
                  {node.lines.slice(0, MAX_DOTS).map((name, index) => (
                    <circle
                      key={name}
                      cx={(index - (count - 1) / 2) * 7 * upp}
                      cy={11 * upp}
                      r={2.8 * upp}
                      fill={dotColorOf(name)}
                    >
                      <title>{name}</title>
                    </circle>
                  ))}
                  {showLabel && (
                    <text
                      className="sch-label"
                      x={9 * upp}
                      y={-6 * upp}
                      style={{ fontSize: (isEnd ? 12 : 11) * upp, strokeWidth: 3 * upp }}
                    >
                      {node.undecided ? undecidedLabel(node.label) : node.label}
                    </text>
                  )}
                </g>
              );
            })}
        </g>

        <g>
          {drawn.map((item) => {
            // 변경 표식이 있으면 NEW · 바뀜 글자, 없고 수립안이면 테두리만 있는 「수립안」 글자
            if (item.change === null && !item.draft) return null;
            const mid = midpointOf(item.points);
            if (mid === null) return null;
            const frameOnly = item.change === null;
            const label = item.change === null ? "수립안" : CHANGE_MARK_BADGE[item.change];
            const fontSize = 11 * upp;
            const width = (label.length * 0.8 + 1) * fontSize;
            const height = 1.7 * fontSize;
            const ink = CHANGE_COLORS.new.halo;
            const solid = CHANGE_COLORS[item.change ?? "new"];
            return (
              <g
                key={`chg-${item.sectionId}`}
                className={`sch-chg-g${item.dim ? " sch-dim" : ""}`}
                data-change={item.change ?? undefined}
                data-draft={frameOnly ? "true" : undefined}
                pointerEvents="none"
              >
                <rect
                  x={mid.gx * grid - width / 2}
                  y={mid.gy * grid - height - 4 * upp}
                  width={width}
                  height={height}
                  rx={3 * upp}
                  fill={frameOnly ? "none" : solid.halo}
                  stroke={frameOnly ? ink : undefined}
                  strokeWidth={frameOnly ? upp : undefined}
                />
                <text
                  className="sch-chg"
                  x={mid.gx * grid}
                  y={mid.gy * grid - height / 2 - 4 * upp}
                  textAnchor="middle"
                  dominantBaseline="central"
                  style={{ fontSize, fill: frameOnly ? ink : solid.on, fontWeight: 700 }}
                >
                  {label}
                </text>
              </g>
            );
          })}
        </g>

        <g>
          {drawn.map((item) => {
            const year = targetYear(item.flat.section.target_open);
            if (year === null || item.single) return null;
            const mid = midpointOf(item.points);
            if (mid === null) return null;
            return (
              <text
                key={`year-${item.sectionId}`}
                className={`sch-year${item.dim ? " sch-dim" : ""}`}
                x={mid.gx * grid}
                y={mid.gy * grid - 6 * upp}
                textAnchor="middle"
                style={{ fontSize: 11 * upp, strokeWidth: 3 * upp }}
              >
                {String(year)}
              </text>
            );
          })}
        </g>
      </svg>

      <div className="sch-zoom over" role="group" aria-label="확대와 축소">
        <button type="button" aria-label="확대" onClick={() => zoomByButton(1 / ZOOM_STEP)}>
          +
        </button>
        <button type="button" aria-label="축소" onClick={() => zoomByButton(ZOOM_STEP)}>
          −
        </button>
      </div>
    </>
  );
}
