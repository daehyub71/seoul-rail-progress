import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { createLayerState, type LayerAction, type LayerState } from "@/lib/layers";
import { flattenSections } from "@/lib/lines";
import { TEST_LINES, TEST_SCHEMATIC } from "@/lib/testdata";

import SchematicView from "./SchematicView";

const sections = flattenSections(TEST_LINES);

function renderView(state: Partial<LayerState> = {}, dispatch = vi.fn<(action: LayerAction) => void>()) {
  const utils = render(
    <SchematicView
      schematic={TEST_SCHEMATIC}
      sections={sections}
      state={createLayerState(state)}
      dispatch={dispatch}
    />,
  );
  return { ...utils, dispatch };
}

/** 구간의 보이는 선(hit 바로 다음 형제)을 찾는다. */
function visiblePathOf(hit: HTMLElement): SVGElement {
  const path = hit.parentElement?.querySelector<SVGElement>(".sch-sec");
  if (!path) throw new Error("보이는 선이 없다");
  return path;
}

const GARAM_1 = "가람선 garam-1 시점 ~ garam-1 종점 · 착공·공사 · 개통 목표 2028년 12월";
const GARAM_2 = "가람선 garam-2 시점 ~ garam-2 종점 · 기본계획 고시 · 개통 목표 2031";

describe("SchematicView", () => {
  it("도식 노선도 그림을 role=img 로 준다", () => {
    renderView();
    expect(screen.getByRole("img", { name: "도식 노선도" })).toBeInTheDocument();
  });

  it("구간마다 누를 수 있는 선이 있고, 이름이 단계와 개통 목표를 말한다", () => {
    renderView();
    expect(screen.getByRole("button", { name: GARAM_1 })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: GARAM_2 })).toBeInTheDocument();
  });

  it("선을 누르면 구간 선택을 보낸다", async () => {
    const { dispatch } = renderView();
    await userEvent.click(screen.getByRole("button", { name: GARAM_2 }));
    expect(dispatch).toHaveBeenCalledWith({ type: "section/select", lineId: "garam", sectionId: "garam-2" });
  });

  it("Enter 키로도 구간을 고른다", () => {
    const { dispatch } = renderView();
    fireEvent.keyDown(screen.getByRole("button", { name: GARAM_1 }), { key: "Enter" });
    expect(dispatch).toHaveBeenCalledWith({ type: "section/select", lineId: "garam", sectionId: "garam-1" });
  });

  it("등급을 끄면 그 등급의 구간이 사라진다", () => {
    renderView({ tiers: { 1: true, 2: false, 3: true } });
    expect(screen.queryByRole("button", { name: GARAM_2 })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: GARAM_1 })).toBeInTheDocument();
  });

  it("연도 상한을 넘는 구간은 숨는다", () => {
    renderView({ yearMax: 2027 });
    expect(screen.queryByRole("button", { name: GARAM_1 })).not.toBeInTheDocument();
    expect(screen.queryByText("2028")).not.toBeInTheDocument();
  });

  it("미정 구간은 includeUndated 가 꺼지면 숨는다", () => {
    renderView({ includeUndated: false });
    expect(screen.queryByRole("button", { name: /garam-3 시점/ })).not.toBeInTheDocument();
  });

  it("개통 목표 연도를 구간 가운데에 적는다", () => {
    renderView();
    expect(screen.getByText("2028")).toBeInTheDocument();
    expect(screen.getByText("2031")).toBeInTheDocument();
  });

  it("노선을 고르면 그 노선 선은 밝고 다른 노선 선은 흐리게 한다", () => {
    renderView({ selectedLineId: "garam" });
    const garam = visiblePathOf(screen.getByRole("button", { name: GARAM_1 }));
    const naru = visiblePathOf(
      screen.getByRole("button", { name: "나루선 naru-1 시점 ~ naru-1 종점 · 시운전 · 개통 목표 2027" }),
    );
    expect(garam).not.toHaveClass("sch-dim");
    expect(naru).toHaveClass("sch-dim");
  });

  it("고른 구간은 굵게 표시된다", () => {
    renderView({ selectedLineId: "garam", selectedSectionId: "garam-2" });
    expect(visiblePathOf(screen.getByRole("button", { name: GARAM_2 }))).toHaveClass("sch-sel");
    expect(visiblePathOf(screen.getByRole("button", { name: GARAM_1 }))).not.toHaveClass("sch-sel");
  });

  it("끝점 이름은 늘 보이고, 만나는 역 이름은 그 노선을 골랐을 때만 보인다", () => {
    const { unmount } = renderView();
    expect(screen.getByText("가역")).toBeInTheDocument();
    expect(screen.queryByText("나역")).not.toBeInTheDocument();
    unmount();
    renderView({ selectedLineId: "garam" });
    expect(screen.getByText("나역")).toBeInTheDocument();
  });

  it("만나는 노선은 노선색 점으로 보이고 이름을 제목으로 단다", () => {
    const { container } = renderView();
    const titles = Array.from(container.querySelectorAll("title")).map((node) => node.textContent);
    expect(titles).toContain("2호선");
  });

  it("환승이라는 말은 쓰지 않는다", () => {
    const { container } = renderView();
    expect(container.textContent ?? "").not.toMatch(/환승/);
  });

  it("확대·축소 단추가 보기 상자를 바꾼다", async () => {
    renderView();
    const svg = screen.getByRole("img", { name: "도식 노선도" });
    const before = svg.getAttribute("viewBox");
    await userEvent.click(screen.getByRole("button", { name: "확대" }));
    const zoomed = svg.getAttribute("viewBox");
    expect(zoomed).not.toBe(before);
    await userEvent.click(screen.getByRole("button", { name: "축소" }));
    expect(svg.getAttribute("viewBox")).not.toBe(zoomed);
  });

  it("하나짜리 구간(역 하나)도 누를 수 있다", async () => {
    const { dispatch } = renderView();
    await userEvent.click(screen.getByRole("button", { name: /garam-3 시점/ }));
    expect(dispatch).toHaveBeenCalledWith({ type: "section/select", lineId: "garam", sectionId: "garam-3" });
  });

  it("고른 노선이 있으면 그 노선의 역이 화면에 맞춰지고, 고르지 않으면 전체가 맞춰진다", () => {
    const dispatch = vi.fn<(action: LayerAction) => void>();
    const { rerender } = render(
      <SchematicView schematic={TEST_SCHEMATIC} sections={sections} state={createLayerState({ selectedLineId: "garam" })} dispatch={dispatch} />,
    );
    const svg = screen.getByRole("img", { name: "도식 노선도" });
    // 가람선 역 x 0~8, y 0~6 → 여백 2칸, 최소 12칸(가로·세로)
    expect(svg.getAttribute("viewBox")).toBe("-60 -90 360 360");
    rerender(
      <SchematicView schematic={TEST_SCHEMATIC} sections={sections} state={createLayerState({ selectedLineId: "naru" })} dispatch={dispatch} />,
    );
    expect(svg.getAttribute("viewBox")).toBe("-60 -60 360 360");
    rerender(
      <SchematicView schematic={TEST_SCHEMATIC} sections={sections} state={createLayerState({ selectedLineId: null })} dispatch={dispatch} />,
    );
    expect(svg.getAttribute("viewBox")).toBe("-30 -30 300 300");
  });

  it("구간 상세를 여닫아도 보기는 옮기지 않는다", () => {
    const dispatch = vi.fn<(action: LayerAction) => void>();
    const { rerender } = render(
      <SchematicView schematic={TEST_SCHEMATIC} sections={sections} state={createLayerState({ selectedLineId: "garam" })} dispatch={dispatch} />,
    );
    const svg = screen.getByRole("img", { name: "도식 노선도" });
    const before = svg.getAttribute("viewBox");
    rerender(
      <SchematicView
        schematic={TEST_SCHEMATIC}
        sections={sections}
        state={createLayerState({ selectedLineId: "garam", selectedSectionId: "garam-2" })}
        dispatch={dispatch}
      />,
    );
    expect(svg.getAttribute("viewBox")).toBe(before);
  });

  it("노선을 고르면 다른 노선의 끝점 이름은 숨고, 고르지 않으면 다시 보인다", () => {
    const { rerender, dispatch } = renderView({ selectedLineId: "garam" });
    expect(screen.getByText("가역")).toBeInTheDocument();
    expect(screen.queryByText("사역")).not.toBeInTheDocument();
    rerender(
      <SchematicView schematic={TEST_SCHEMATIC} sections={sections} state={createLayerState()} dispatch={dispatch} />,
    );
    expect(screen.getByText("사역")).toBeInTheDocument();
  });
});
