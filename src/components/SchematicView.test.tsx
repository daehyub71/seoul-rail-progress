import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { createLayerState, type LayerAction, type LayerState } from "@/lib/layers";
import { CHANGE_COLORS } from "@/lib/colors";
import { flattenSections } from "@/lib/lines";
import type { ChangeMark } from "@/lib/types";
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

describe("SchematicView 변경 표식 (F19)", () => {
  const marked = flattenSections(TEST_LINES, new Map([["garam-1", "new"], ["naru-1", "changed"]]));

  function renderMarked(state: Partial<LayerState> = {}) {
    return render(
      <SchematicView schematic={TEST_SCHEMATIC} sections={marked} state={createLayerState(state)} dispatch={vi.fn()} />,
    );
  }

  it("표식이 있는 구간 밑에 같은 색의 번짐 선을 깐다 — 누르기 대상이 아니다", () => {
    const { container } = renderMarked();
    const halo = container.querySelector<SVGPathElement>('path.sch-halo[data-change="new"]');
    expect(halo).not.toBeNull();
    expect(halo?.getAttribute("stroke")).toBe(CHANGE_COLORS.new.halo);
    expect(halo?.style.pointerEvents || halo?.getAttribute("pointer-events")).toBe("none");
  });

  it("구간 가운데 글자 표식(NEW · 바뀜)을 붙인다", () => {
    const { container } = renderMarked();
    const badges = Array.from(container.querySelectorAll("text.sch-chg")).map((el) => el.textContent);
    expect(badges).toContain("NEW");
    expect(badges).toContain("바뀜");
  });

  // garam-2 를 수립안으로 — 변경 표식이 없는 수립안 구간
  const DRAFT_LINES = TEST_LINES.map((line) =>
    line.id === "garam"
      ? { ...line, sections: line.sections.map((s) => (s.id === "garam-2" ? { ...s, plan_status: "draft" as const } : s)) }
      : line,
  );

  it("수립안 구간의 접근 이름에 수립안(고시 전)을 넣는다", () => {
    render(
      <SchematicView
        schematic={TEST_SCHEMATIC}
        sections={flattenSections(DRAFT_LINES)}
        state={createLayerState()}
        dispatch={vi.fn()}
      />,
    );
    expect(screen.getByRole("button", { name: `${GARAM_2} · 수립안(고시 전)` })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: GARAM_1 })).toBeInTheDocument();
  });

  it("변경 표식이 없는 수립안 구간에는 테두리만 있는 수립안 글자 표식을 붙인다", () => {
    const { container } = render(
      <SchematicView
        schematic={TEST_SCHEMATIC}
        sections={flattenSections(DRAFT_LINES)}
        state={createLayerState()}
        dispatch={vi.fn()}
      />,
    );
    const mark = container.querySelector('g[data-draft="true"]');
    expect(mark?.querySelector("text.sch-chg")?.textContent).toBe("수립안");
    const frame = mark?.querySelector("rect");
    expect(frame?.getAttribute("fill")).toBe("none");
    expect(frame?.getAttribute("stroke")).toBe(CHANGE_COLORS.new.halo);
    expect(container.querySelectorAll('g[data-draft="true"]').length).toBe(1);
  });

  it("변경 표식이 있는 수립안 구간은 NEW · 바뀜 글자만 붙인다", () => {
    const both = flattenSections(
      DRAFT_LINES,
      new Map<string, ChangeMark>([["garam-2", "new"]]),
    );
    const { container } = render(
      <SchematicView schematic={TEST_SCHEMATIC} sections={both} state={createLayerState()} dispatch={vi.fn()} />,
    );
    const badges = Array.from(container.querySelectorAll("text.sch-chg")).map((el) => el.textContent);
    expect(badges).toContain("NEW");
    expect(badges).not.toContain("수립안");
  });

  it("표식이 없으면 번짐 선도 글자 표식도 없다", () => {
    const { container } = render(
      <SchematicView schematic={TEST_SCHEMATIC} sections={sections} state={createLayerState()} dispatch={vi.fn()} />,
    );
    expect(container.querySelectorAll(".sch-halo").length).toBe(0);
    expect(container.querySelectorAll("text.sch-chg").length).toBe(0);
  });

  it("위치 미정 노드는 점선 고리와 「위치 미정」 이름표", () => {
    const schematic = {
      ...TEST_SCHEMATIC,
      nodes: TEST_SCHEMATIC.nodes.map((n) => (n.id === "나" ? { ...n, label: "나들", lines: [], undecided: true } : n)),
    };
    const { container } = render(
      <SchematicView schematic={schematic} sections={sections} state={createLayerState({ selectedLineId: "garam" })} dispatch={vi.fn()} />,
    );
    const node = container.querySelector(".sch-node.sch-undecided");
    expect(node).not.toBeNull();
    expect(node).toHaveTextContent("나들 · 위치 미정");
  });
});
