import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { createLayerState } from "@/lib/layers";
import type { LayerState } from "@/lib/layers";
import { flattenSections } from "@/lib/lines";
import { TEST_LINES, makeSection } from "@/lib/testdata";
import type { Line } from "@/lib/types";

import LinePicker from "./LinePicker";

function setup(overrides: Partial<LayerState> = {}, lines: Line[] = TEST_LINES) {
  const dispatch = vi.fn();
  render(
    <LinePicker
      lines={lines}
      sections={flattenSections(lines)}
      state={createLayerState(overrides)}
      dispatch={dispatch}
    />,
  );
  return dispatch;
}

function names(): string[] {
  const nav = screen.getByRole("navigation", { name: "신규 노선 고르기" });
  return within(nav)
    .getAllByRole("button")
    .map((button) => button.getAttribute("data-line-id") ?? "");
}

// 순서 확인용 가상 노선 — lines.json 순서와 등급 순서를 일부러 어긋나게 둔다
const ORDER_LINES: Line[] = [
  { id: "daon", name: "다온선", videos: [], sections: [makeSection("daon-1", 1, null)] },
  { id: "naru", name: "나루선", videos: [], sections: [makeSection("naru-1", 3, "2030")] },
  { id: "haneul", name: "하늘선", videos: [], sections: [makeSection("haneul-1", 5, "2028")] },
  {
    id: "garam",
    name: "가람선",
    videos: [],
    // 구상 구간이 있어도 공사 중 구간이 하나라도 있으면 공사 중 노선으로 본다
    sections: [makeSection("garam-1", 2, null), makeSection("garam-2", 6, "2027")],
  },
  { id: "baram", name: "바람선", videos: [], sections: [makeSection("baram-1", 4, null)] },
  { id: "yeolin", name: "열린선", videos: [], sections: [makeSection("yeolin-1", 7, "2025")] },
];

describe("LinePicker", () => {
  it("신규 노선마다 이름이 노선 이름인 버튼을 그린다", () => {
    setup();
    const nav = screen.getByRole("navigation", { name: "신규 노선 고르기" });
    expect(within(nav).getAllByRole("button")).toHaveLength(3);
    for (const line of TEST_LINES) {
      expect(within(nav).getByRole("button", { name: line.name })).toBeInTheDocument();
    }
  });

  it("등급이 앞선 순(공사 중 → 확정 계획 → 구상), 같은 등급 안에서는 이름순으로 늘어놓는다", () => {
    setup({}, ORDER_LINES);
    expect(names()).toEqual(["garam", "haneul", "naru", "baram", "daon", "yeolin"]);
  });

  it("버튼에 그 노선의 가장 앞선 등급을 적어 둔다", () => {
    setup({}, ORDER_LINES);
    expect(screen.getByRole("button", { name: "가람선" })).toHaveAttribute("data-tier", "1");
    expect(screen.getByRole("button", { name: "나루선" })).toHaveAttribute("data-tier", "2");
    expect(screen.getByRole("button", { name: "다온선" })).toHaveAttribute("data-tier", "3");
    expect(screen.getByRole("button", { name: "가람선" })).toHaveAccessibleDescription(/공사 중/);
    expect(screen.getByRole("button", { name: "다온선" })).toHaveAccessibleDescription(/구상/);
  });

  it("누르면 그 노선의 첫 구간(개통 목표 순)을 고른다 — 상세가 열린다", async () => {
    const dispatch = setup();
    // 나루선: naru-1(2027) 이 naru-2(미정)보다 앞이다
    await userEvent.click(screen.getByRole("button", { name: "나루선" }));
    expect(dispatch).toHaveBeenCalledWith({ type: "section/select", lineId: "naru", sectionId: "naru-1" });
  });

  it("고른 버튼만 aria-pressed 가 참이다", () => {
    setup({ selectedLineId: "naru" });
    expect(screen.getByRole("button", { name: "나루선" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "가람선" })).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByRole("button", { name: "마루선" })).toHaveAttribute("aria-pressed", "false");
  });

  it("선형이 없는 노선(모든 구간이 none)에는 '지도 없음'을 붙이고, 눌러도 고를 수 있다", async () => {
    const dispatch = setup();
    const maru = screen.getByRole("button", { name: "마루선" });
    expect(within(maru).getByText("지도 없음")).toBeInTheDocument();
    expect(maru).toHaveAccessibleDescription(/지도 없음/);
    expect(maru).toBeEnabled();
    await userEvent.click(maru);
    expect(dispatch).toHaveBeenCalledWith({ type: "section/select", lineId: "maru", sectionId: "maru-1" });
  });

  it("구간 하나라도 선형이 있으면 '지도 없음'을 붙이지 않는다", () => {
    setup();
    // 가람선: osm 1구간 + none 2구간 · 나루선: osm-line 2구간
    expect(within(screen.getByRole("button", { name: "가람선" })).queryByText("지도 없음")).not.toBeInTheDocument();
    expect(within(screen.getByRole("button", { name: "나루선" })).queryByText("지도 없음")).not.toBeInTheDocument();
    expect(screen.getAllByText("지도 없음")).toHaveLength(1);
  });

  it("필터에 걸러진 노선도 숨기지 않고 싣되, 가려졌음을 알린다", async () => {
    const dispatch = setup({ tiers: { 1: true, 2: true, 3: false } });
    const maru = screen.getByRole("button", { name: "마루선" });
    expect(maru).toHaveAttribute("data-filtered", "true");
    expect(maru).toHaveAccessibleDescription(/가려/);
    expect(screen.getByRole("button", { name: "가람선" })).toHaveAttribute("data-filtered", "false");
    expect(screen.getByRole("button", { name: "가람선" })).not.toHaveAccessibleDescription(/가려/);
    await userEvent.click(maru);
    expect(dispatch).toHaveBeenCalledWith({ type: "section/select", lineId: "maru", sectionId: "maru-1" });
  });

  it("고른 노선이 필터에 걸러져도 버튼 글자를 흐리게 하지 않고 '걸러짐' 표시만 단다", () => {
    setup({ selectedLineId: "maru", tiers: { 1: true, 2: true, 3: false } });
    const maru = screen.getByRole("button", { name: "마루선" });
    expect(maru).toHaveAttribute("aria-pressed", "true");
    expect(within(maru).getByText("걸러짐")).toBeInTheDocument();
    expect(maru.className).not.toMatch(/text-muted/);
  });

  it("고르지 않은 노선이 걸러지면 글자도 흐리게 한다", () => {
    setup({ tiers: { 1: true, 2: true, 3: false } });
    const maru = screen.getByRole("button", { name: "마루선" });
    expect(within(maru).getByText("걸러짐")).toBeInTheDocument();
    expect(maru.className).toMatch(/text-muted/);
  });

  it("연도 필터로 보이는 구간이 하나도 없으면 걸러진 것으로 본다", () => {
    setup({ yearMax: 2027, includeUndated: false });
    // 가람선은 2028-12 · 2031 · 미정뿐, 나루선은 2027 구간이 있다
    expect(screen.getByRole("button", { name: "가람선" })).toHaveAttribute("data-filtered", "true");
    expect(screen.getByRole("button", { name: "나루선" })).toHaveAttribute("data-filtered", "false");
  });

  it("Tab 으로 들어와 Enter·Space 로 고른다", async () => {
    const dispatch = setup();
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "가람선" })).toHaveFocus();
    await userEvent.keyboard("{Enter}");
    expect(dispatch).toHaveBeenLastCalledWith({ type: "section/select", lineId: "garam", sectionId: "garam-1" });
    await userEvent.keyboard(" ");
    expect(dispatch).toHaveBeenCalledTimes(2);
  });

  it("Tab 은 고른 버튼으로 들어오고, 버튼 줄은 탭 한 번으로 지나간다", async () => {
    setup({ selectedLineId: "naru" });
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "나루선" })).toHaveFocus();
    await userEvent.tab();
    expect(document.body).toHaveFocus();
  });

  it("좌우 화살표 · Home · End 로 버튼 사이를 옮겨 다닌다", async () => {
    const dispatch = setup();
    await userEvent.tab();
    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByRole("button", { name: "나루선" })).toHaveFocus();
    await userEvent.keyboard("{End}");
    expect(screen.getByRole("button", { name: "마루선" })).toHaveFocus();
    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByRole("button", { name: "마루선" })).toHaveFocus();
    await userEvent.keyboard("{ArrowLeft}");
    expect(screen.getByRole("button", { name: "나루선" })).toHaveFocus();
    await userEvent.keyboard("{Home}");
    expect(screen.getByRole("button", { name: "가람선" })).toHaveFocus();
    // 옮겨 다니는 것만으로는 고르지 않는다
    expect(dispatch).not.toHaveBeenCalled();
    await userEvent.keyboard("{End}{Enter}");
    expect(dispatch).toHaveBeenCalledWith({ type: "section/select", lineId: "maru", sectionId: "maru-1" });
  });

  it("노선이 없으면 빈 버튼 줄을 그린다", () => {
    setup({}, []);
    const nav = screen.getByRole("navigation", { name: "신규 노선 고르기" });
    expect(within(nav).queryAllByRole("button")).toHaveLength(0);
  });

  it("hideNoMapBadge 가 켜지면(도식 보기) 선형이 없는 노선에도 '지도 없음'을 달지 않는다", () => {
    const dispatch = vi.fn();
    render(
      <LinePicker
        lines={TEST_LINES}
        sections={flattenSections(TEST_LINES)}
        state={createLayerState()}
        dispatch={dispatch}
        hideNoMapBadge
      />,
    );
    const maru = screen.getByRole("button", { name: "마루선" });
    expect(within(maru).queryByText("지도 없음")).not.toBeInTheDocument();
    expect(maru).not.toHaveAccessibleDescription(/지도 없음/);
  });
});
