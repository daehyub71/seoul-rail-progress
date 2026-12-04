import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { COLORS } from "@/lib/colors";
import { existingLineNameOf } from "@/lib/colors";
import { CHANGE_COLORS, CHANGE_HALO } from "@/lib/colors";
import { createLayerState, type LayerState } from "@/lib/layers";
import { flattenSections } from "@/lib/lines";
import { TEST_DATA, TEST_LINES, makeSection } from "@/lib/testdata";
import type { ChangeMark, Line, SectionFeatureCollection } from "@/lib/types";

import RailMap from "./RailMap";

// Leaflet 은 jsdom 에서 그리지 못한다 — react-leaflet 을 흉내 내고 무엇을 어떤 모양으로 넘기는지만 본다.
const fake = vi.hoisted(() => ({
  zoom: 12,
  size: { x: 1000, y: 700 },
  fitBounds: vi.fn(),
}));

vi.mock("leaflet/dist/leaflet.css", () => ({}));
vi.mock("leaflet", () => {
  const divIcon = (options: Record<string, unknown>) => ({ options });
  return { default: { canvas: () => ({ kind: "canvas" }), divIcon }, canvas: () => ({ kind: "canvas" }), divIcon };
});

interface MockPathProps {
  positions?: unknown;
  center?: unknown;
  pathOptions?: Record<string, unknown>;
  interactive?: boolean;
  renderer?: unknown;
  eventHandlers?: { click?: () => void };
  children?: ReactNode;
}

vi.mock("react-leaflet", () => {
  const map = {
    fitBounds: fake.fitBounds,
    getZoom: () => fake.zoom,
    getSize: () => fake.size,
    // 경도 131.00 → x 400, 131.01 → x 500 · 위도 37.02 → y 200, 37.00 → y 400
    latLngToContainerPoint: ([lat, lon]: [number, number]) => ({
      x: (lon - 131) * 10000 + 400,
      y: (37.02 - lat) * 10000 + 200,
    }),
  };
  return {
    MapContainer: ({ children }: { children: ReactNode }) => <div data-testid="map-container">{children}</div>,
    ZoomControl: () => null,
    useMap: () => map,
    useMapEvents: () => map,
    Polyline: ({ positions, pathOptions, interactive, renderer, eventHandlers }: MockPathProps) => (
      <div
        data-testid="polyline"
        data-positions={JSON.stringify(positions)}
        data-options={JSON.stringify(pathOptions)}
        data-interactive={String(interactive !== false)}
        data-canvas={String(renderer !== undefined)}
        onClick={eventHandlers?.click}
      />
    ),
    // 표식은 버튼처럼 누를 수 있고, 어떤 자리·아이콘(HTML)인지 그대로 넘긴다
    Marker: ({
      position,
      icon,
      eventHandlers,
      children,
    }: {
      position?: unknown;
      icon?: { options?: { html?: string } };
      eventHandlers?: { click?: () => void; keypress?: (event: { originalEvent: { key: string } }) => void };
      children?: ReactNode;
    }) => (
      <span
        role="button"
        tabIndex={0}
        data-testid="marker"
        data-center={JSON.stringify(position)}
        data-html={icon?.options?.html ?? ""}
        onClick={eventHandlers?.click}
        onKeyPress={(event) => eventHandlers?.keypress?.({ originalEvent: { key: event.key } })}
      >
        {children}
      </span>
    ),
    CircleMarker: ({ center, pathOptions, children }: MockPathProps) => (
      <div data-testid="circle" data-center={JSON.stringify(center)} data-options={JSON.stringify(pathOptions)}>
        {children}
      </div>
    ),
    Tooltip: ({
      className,
      direction,
      offset,
      children,
    }: {
      className?: string;
      direction?: string;
      offset?: [number, number];
      children?: ReactNode;
    }) => (
      <div data-testid="tooltip" className={className} data-direction={direction} data-offset={JSON.stringify(offset)}>
        {children}
      </div>
    ),
  };
});

const SECTIONS = flattenSections(TEST_LINES);

function renderMap(overrides: Partial<LayerState> = {}, sections: ReturnType<typeof flattenSections> = SECTIONS) {
  const dispatch = vi.fn();
  const props = {
    sections,
    sectionFeatures: TEST_DATA.sectionFeatures,
    existing: TEST_DATA.existing,
    stations: TEST_DATA.stations,
    dispatch,
  };
  const view = render(<RailMap {...props} state={createLayerState(overrides)} />);
  const rerenderWith = (next: Partial<LayerState>) =>
    view.rerender(<RailMap {...props} state={createLayerState(next)} />);
  return { dispatch, rerenderWith };
}

interface Drawn {
  el: HTMLElement;
  positions: number[][][];
  options: Record<string, unknown>;
  interactive: boolean;
  canvas: boolean;
}

function polylines(): Drawn[] {
  return screen.getAllByTestId("polyline").map((el) => ({
    el,
    positions: JSON.parse(el.dataset.positions ?? "null") as number[][][],
    options: JSON.parse(el.dataset.options ?? "{}") as Record<string, unknown>,
    interactive: el.dataset.interactive === "true",
    canvas: el.dataset.canvas === "true",
  }));
}

/** 그 위도에 놓인 가로 선들(가람선 37.0 · 나루선 37.01 · 한강 37.005). */
const atLat = (lat: number) => polylines().filter((p) => p.positions[0][0][0] === lat && p.positions[0][1][0] === lat);
const visibleLine = (lat: number) => atLat(lat).find((p) => p.options.color !== COLORS.casing && p.options.opacity !== 0);
const hitLine = (lat: number) => atLat(lat).find((p) => p.interactive);
const markerAt = (center: number[]) => {
  const found = screen.getAllByTestId("marker").find((el) => el.dataset.center === JSON.stringify(center));
  if (found === undefined) throw new Error(`표식 없음: ${center}`);
  return found;
};
const tooltips = (className: string) =>
  screen.queryAllByTestId("tooltip").filter((el) => el.className.split(" ").includes(className));

beforeEach(() => {
  fake.zoom = 12;
  fake.size = { x: 1000, y: 700 };
  fake.fitBounds.mockClear();
});

describe("RailMap", () => {
  it("이름 붙은 지도 영역을 그린다", () => {
    renderMap();
    expect(screen.getByRole("application", { name: "수도권 철도 지도" })).toBeInTheDocument();
  });

  it("한강은 굵은 어두운 파란 선, 캔버스 · 비상호작용", () => {
    renderMap();
    const river = visibleLine(37.005);
    expect(river?.options).toMatchObject({ color: COLORS.river, weight: 12 });
    expect(river?.canvas).toBe(true);
    expect(river?.interactive).toBe(false);
  });

  it("운영 노선은 노선색 · 굵기 1.6 · 반투명 0.5 · 캔버스 · 비상호작용 (F1)", () => {
    renderMap();
    const line2 = polylines().find((p) => p.options.color === "#00A84D");
    expect(line2?.options).toMatchObject({ weight: 1.6, opacity: 0.5 });
    expect(line2?.canvas).toBe(true);
    expect(line2?.interactive).toBe(false);
  });

  it("꺼 둔 운영 노선은 그리지 않는다 (F4)", () => {
    renderMap({ existingOff: ["2호선"] });
    expect(polylines().some((p) => p.options.color === "#00A84D")).toBe(false);
    expect(polylines().some((p) => p.options.color === "#2C6FCF")).toBe(true);
  });

  it("고른 노선은 굵기 7 · 불투명 + 어두운 테두리선, 나머지는 굵기 2.5 · 반투명", () => {
    renderMap({ selectedLineId: "garam" });
    expect(visibleLine(37.0)?.options).toMatchObject({ color: COLORS.amber, weight: 7, opacity: 1 });
    expect(atLat(37.0).some((p) => p.options.color === COLORS.casing && p.options.weight === 12)).toBe(true);
    expect(visibleLine(37.01)?.options).toMatchObject({ weight: 2.5, opacity: 0.5 });
  });

  it("등급에 따라 선 모양이 다르다 — ② 파선 (F2)", () => {
    const lines = [{ ...TEST_LINES[0], sections: [{ ...TEST_LINES[0].sections[0], stage: 3 as const }] }];
    render(
      <RailMap
        sections={flattenSections(lines)}
        sectionFeatures={TEST_DATA.sectionFeatures}
        existing={TEST_DATA.existing}
        stations={TEST_DATA.stations}
        state={createLayerState()}
        dispatch={vi.fn()}
      />,
    );
    expect(visibleLine(37.0)?.options).toMatchObject({ color: COLORS.amberPale, dashArray: "8 7" });
  });

  it("등급을 끄거나 연도 필터에 걸린 구간은 그리지 않는다 (F5 · F14)", () => {
    const { rerenderWith } = renderMap({ tiers: { 1: false, 2: true, 3: true } });
    expect(atLat(37.0)).toHaveLength(0);
    expect(atLat(37.01)).toHaveLength(0);
    rerenderWith({ yearMax: 2027, includeUndated: false });
    expect(atLat(37.0)).toHaveLength(0);
    expect(atLat(37.01).length).toBeGreaterThan(0);
  });

  it("구간을 누르면 그 노선 · 구간을 고른다", () => {
    const { dispatch } = renderMap();
    const hit = hitLine(37.0);
    expect(hit).toBeDefined();
    fireEvent.click(hit!.el);
    expect(dispatch).toHaveBeenCalledWith({ type: "section/select", lineId: "garam", sectionId: "garam-1" });
  });

  it("공유 선형을 누르면 노선만 고른다", () => {
    const { dispatch } = renderMap();
    fireEvent.click(hitLine(37.01)!.el);
    expect(dispatch).toHaveBeenCalledWith({ type: "line/select", lineId: "naru" });
  });

  it("고른 노선의 구간 가운데에 설명 상자를 붙인다 (F13)", () => {
    renderMap({ selectedLineId: "garam" });
    const [callout] = tooltips("callout");
    expect(callout).toHaveTextContent("가람선 · 공사 중");
    expect(callout).toHaveTextContent("개통 목표 2028년 12월");
    expect(callout.className).toBe("callout");
    expect(tooltips("callout")).toHaveLength(1);
  });

  it("공유 선형의 설명 상자는 구간 수를 밝힌다", () => {
    renderMap({ selectedLineId: "naru" });
    const [callout] = tooltips("callout");
    expect(callout).toHaveTextContent("나루선 · 공사 중");
    expect(callout).toHaveTextContent("구간 2개");
  });

  it("고른 노선의 가까운 운영 역에 이름표를 붙인다 — 여러 노선과 만나는 역은 고리 표식", () => {
    renderMap({ selectedLineId: "garam" });
    const [pill] = tooltips("pill");
    expect(pill).toHaveTextContent("다솔");
    const dot = markerAt([37.0, 131.02]);
    expect(dot.dataset.html).toContain('data-ring="true"');
  });

  it("역 표식에 초점을 두고 Enter 를 눌러도 누른 것과 같다 — 다른 키는 아무 일도 하지 않는다", () => {
    renderMap({ selectedLineId: "garam" });
    fireEvent.keyPress(markerAt([37.0, 131.02]), { key: "a", charCode: 97 });
    expect(tooltips("station-box")).toHaveLength(0);
    fireEvent.keyPress(markerAt([37.0, 131.02]), { key: "Enter", charCode: 13 });
    expect(tooltips("station-box")[0]).toHaveTextContent("다솔");
  });

  it("가까운 기존 역 표식을 누르면 만나는 노선 이름을 상자로 보여 주고 그 노선들을 켠다 — 환승역이라고 쓰지 않는다", () => {
    const { dispatch } = renderMap({ selectedLineId: "garam" });
    fireEvent.click(markerAt([37.0, 131.02]));
    const box = tooltips("station-box")[0];
    expect(box).toHaveTextContent("다솔");
    expect(box).toHaveTextContent("만나는 노선");
    expect(box).not.toHaveTextContent("환승");
    for (const name of ["경부선", "2호선"].map((csv) => existingLineNameOf(csv) as string)) {
      expect(dispatch).toHaveBeenCalledWith({ type: "existing/set", name, on: true });
    }
  });

  it("역 하나짜리 구간의 표식은 등급 고리로 그리고, 누르면 그 구간을 고른다 (F6 · 점 구간)", () => {
    const point: Line = {
      id: "pl",
      name: "부분선",
      videos: [],
      sections: [makeSection("pl-2", 5, null, { geometry_kind: "point", from: "예역", to: "예역" })],
    };
    const features: SectionFeatureCollection = {
      type: "FeatureCollection",
      features: [
        {
          type: "Feature",
          geometry: { type: "Point", coordinates: [131.02, 37.0] },
          properties: { geometry_kind: "point", line_id: "pl", section_id: "pl-2" },
        },
      ],
    };
    const dispatch = vi.fn();
    render(
      <RailMap
        sections={flattenSections([point])}
        sectionFeatures={features}
        existing={TEST_DATA.existing}
        stations={TEST_DATA.stations}
        state={createLayerState()}
        dispatch={dispatch}
      />,
    );
    const mark = markerAt([37.0, 131.02]);
    expect(mark.dataset.html).toContain('data-tier="1"');
    expect(mark).toHaveTextContent("예역");
    fireEvent.click(mark);
    expect(dispatch).toHaveBeenCalledWith({ type: "section/select", lineId: "pl", sectionId: "pl-2" });
  });

  it("고르지 않은 노선에는 설명 상자 · 역 이름표가 없고, 구간 연도 표식만 있다 (F13)", () => {
    renderMap({ selectedLineId: "naru" });
    expect(tooltips("pill")).toHaveLength(0);
    expect(tooltips("year-mark").map((el) => el.textContent)).toEqual(["2028"]);
  });

  it("확대 단계가 낮으면 역 이름표 · 연도 표식을 숨긴다", () => {
    fake.zoom = 9.5;
    const { rerenderWith } = renderMap({ selectedLineId: "garam" });
    expect(tooltips("pill")).toHaveLength(0);
    expect(tooltips("callout")).toHaveLength(1);
    rerenderWith({ selectedLineId: "naru" });
    expect(tooltips("year-mark")).toHaveLength(0);
  });

  it("휴대폰 폭에서 설명 상자가 화면 밖으로 나가지 않게 방향을 뒤집는다", () => {
    fake.size = { x: 360, y: 640 };
    renderMap({ selectedLineId: "garam" });
    // 구간 가운데가 x 500 — 화면(360) 오른쪽 밖이라 오른쪽에 놓을 수 없다
    expect(tooltips("callout")[0].dataset.direction).not.toBe("right");
  });

  it("고른 노선이 바뀌면 그 노선 범위로 맞춘다 — 왼쪽 패널 · 아래 버튼 줄만큼 여백", () => {
    const { rerenderWith } = renderMap({ selectedLineId: "garam" });
    expect(fake.fitBounds).toHaveBeenCalledTimes(1);
    const [bounds, options] = fake.fitBounds.mock.calls[0] as [number[][], { paddingTopLeft: number[]; paddingBottomRight: number[] }];
    expect(bounds).toEqual([
      [37.0, 131.0],
      [37.0, 131.02],
    ]);
    expect(options.paddingTopLeft[0]).toBeGreaterThanOrEqual(280);
    expect(options.paddingBottomRight[1]).toBeGreaterThanOrEqual(90);

    rerenderWith({ selectedLineId: "garam", selectedSectionId: "garam-1", existingOff: ["1호선"] });
    expect(fake.fitBounds).toHaveBeenCalledTimes(1);

    rerenderWith({ selectedLineId: "naru" });
    expect(fake.fitBounds).toHaveBeenCalledTimes(2);
  });

  it("구간 상세가 열린 채 노선이 고쳐지면 오른쪽 여백을 패널 폭만큼 주고, 패널을 닫아도 다시 맞추지 않는다", () => {
    const { rerenderWith } = renderMap({ selectedLineId: "garam", selectedSectionId: "garam-1" });
    const [, options] = fake.fitBounds.mock.calls[0] as [unknown, { paddingBottomRight: number[] }];
    expect(options.paddingBottomRight[0]).toBeGreaterThanOrEqual(370);
    rerenderWith({ selectedLineId: "garam", selectedSectionId: null });
    expect(fake.fitBounds).toHaveBeenCalledTimes(1);
  });

  it("선형이 없는 노선을 고르거나 아무것도 고르지 않으면 범위를 바꾸지 않는다", () => {
    const { rerenderWith } = renderMap();
    rerenderWith({ selectedLineId: "maru" });
    expect(fake.fitBounds).not.toHaveBeenCalled();
  });
});

describe("RailMap 변경 표식 (F19)", () => {
  // 선형이 있는 구간에 표식을 붙인다 — garam-1 은 NEW, naru-1 은 바뀜 (garam-3 은 점 구간이라 번짐 선이 없다)
  const MARKED = flattenSections(TEST_LINES, new Map<string, ChangeMark>([["garam-1", "new"], ["naru-1", "changed"]]));

  it("표식이 있는 구간의 선 밑에 같은 색의 번짐 선을 interactive 없이 깐다", () => {
    renderMap({}, MARKED);
    const halos = polylines().filter((line) => line.options.color === CHANGE_COLORS.new.halo);
    expect(halos.length).toBeGreaterThan(0);
    for (const halo of halos) {
      expect(halo.options.weight).toBe(CHANGE_HALO.weight);
      expect(halo.interactive).toBe(false);
    }
  });

  it("바뀐 구간에도 바뀜 색 번짐 선을 그린다", () => {
    renderMap({}, MARKED);
    expect(polylines().some((line) => line.options.color === CHANGE_COLORS.changed.halo)).toBe(true);
  });

  it("표식이 없으면 번짐 선이 없다", () => {
    renderMap({}, SECTIONS);
    const colors = polylines().map((line) => line.options.color);
    expect(colors).not.toContain(CHANGE_COLORS.new.halo);
    expect(colors).not.toContain(CHANGE_COLORS.changed.halo);
  });

  it("수립안 구간은 설명 상자에 수립안 · 고시 전 표식을 달고, 변경 표식이 없어도 붙는다", () => {
    const draft: Line = {
      ...TEST_LINES[0],
      sections: [{ ...TEST_LINES[0].sections[0], plan_status: "draft" }],
    };
    renderMap({ selectedLineId: "garam" }, flattenSections([draft]));
    const badge = document.querySelector('.chg-badge[data-kind="draft"]');
    expect(badge).not.toBeNull();
    expect(badge).toHaveTextContent("수립안 · 고시 전");
    expect(tooltips("callout")[0]).toHaveTextContent("수립안 · 고시 전");
  });

  it("수립안이 아닌 구간의 설명 상자에는 수립안 표식이 없다", () => {
    renderMap({ selectedLineId: "garam" }, SECTIONS);
    expect(document.querySelector('.chg-badge[data-kind="draft"]')).toBeNull();
  });

  it("수립안 역 하나짜리 구간의 역 표식 이름에도 수립안(고시 전)을 넣는다", () => {
    const point: Line = {
      id: "pl",
      name: "부분선",
      videos: [],
      sections: [makeSection("pl-2", 5, null, { geometry_kind: "point", from: "예역", to: "예역", plan_status: "draft" })],
    };
    const features: SectionFeatureCollection = {
      type: "FeatureCollection",
      features: [
        {
          type: "Feature",
          geometry: { type: "Point", coordinates: [131.02, 37.0] },
          properties: { geometry_kind: "point", line_id: "pl", section_id: "pl-2" },
        },
      ],
    };
    render(
      <RailMap
        sections={flattenSections([point])}
        sectionFeatures={features}
        existing={TEST_DATA.existing}
        stations={TEST_DATA.stations}
        state={createLayerState()}
        dispatch={vi.fn()}
      />,
    );
    expect(markerAt([37.0, 131.02]).dataset.html).toContain("수립안(고시 전)");
  });

  it("설명 상자에 NEW 글자 표식을 붙인다", () => {
    renderMap({ selectedLineId: "garam" }, MARKED);
    const badge = document.querySelector('.chg-badge[data-kind="new"]');
    expect(badge).not.toBeNull();
    expect(badge).toHaveTextContent("NEW");
  });
});

