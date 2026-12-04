import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useReducer } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { createLayerState, layersReducer } from "@/lib/layers";
import type { LayerState } from "@/lib/layers";
import { flattenSections, yearRange } from "@/lib/lines";
import { TEST_LINES } from "@/lib/testdata";

import LayerPanel from "./LayerPanel";
import type { ExistingLineInfo } from "./props";

// 가상 데이터: 공사 중 3 · 확정 계획 1 · 구상 2구간, 개통 목표 2027~2031, 미정 3구간
const SECTIONS = flattenSections(TEST_LINES);
const RANGE = yearRange(SECTIONS);
const EXISTING: ExistingLineInfo[] = [
  { name: "1호선", color: "#2C6FCF" },
  { name: "2호선", color: "#2DB24A" },
  { name: "기타 철도", color: "#56617A" },
];

function setup(
  overrides: Partial<LayerState> = {},
  range: { min: number; max: number } | null = RANGE,
  changedCount = 0,
  onOpenChanges?: () => void,
) {
  const dispatch = vi.fn();
  render(
    <LayerPanel
      existingLines={EXISTING}
      yearRange={range}
      sections={SECTIONS}
      state={createLayerState(overrides)}
      changedCount={changedCount}
      onOpenChanges={onOpenChanges}
      dispatch={dispatch}
    />,
  );
  return dispatch;
}

/** 실제 reducer 에 물려 상태가 도는지 보는 껍데기. */
function Wired() {
  const [state, dispatch] = useReducer(layersReducer, createLayerState());
  return (
    <LayerPanel existingLines={EXISTING} yearRange={RANGE} sections={SECTIONS} state={state} dispatch={dispatch} />
  );
}

/** 휴대폰 폭인 것처럼 matchMedia 를 흉내 낸다. */
function stubMatchMedia(matches: boolean) {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: (query: string) => ({
      matches,
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
    }),
  });
}

afterEach(() => {
  Reflect.deleteProperty(window, "matchMedia");
});

describe("LayerPanel — 신규 노선 등급 (F2·F5)", () => {
  it("표시 설정 영역에 등급 3종 체크박스를 이름·구간 수와 함께 그린다", () => {
    setup();
    const panel = screen.getByRole("region", { name: "표시 설정" });
    const group = within(panel).getByRole("group", { name: "신규 노선" });
    const boxes = within(group).getAllByRole("checkbox");
    expect(boxes).toHaveLength(3);
    expect(boxes[0]).toHaveAccessibleName(/공사 중.*3구간/);
    expect(boxes[1]).toHaveAccessibleName(/확정 계획.*1구간/);
    expect(boxes[2]).toHaveAccessibleName(/구상.*2구간/);
    for (const box of boxes) expect(box).toBeChecked();
  });

  it("등급마다 선 모양 견본이 있다 — 실선 · 파선 · 점선 (N4)", () => {
    setup();
    const group = screen.getByRole("group", { name: "신규 노선" });
    const samples = group.querySelectorAll("svg[data-tier]");
    expect(samples).toHaveLength(3);
    const dash = (i: number) => samples[i].querySelector("path")?.getAttribute("stroke-dasharray") ?? null;
    expect(dash(0)).toBeNull();
    expect(dash(1)).not.toBeNull();
    expect(dash(2)).not.toBeNull();
    expect(dash(1)).not.toBe(dash(2));
    for (const sample of samples) expect(sample).toHaveAttribute("aria-hidden", "true");
  });

  it("등급을 누르면 tier/toggle 을 보낸다", async () => {
    const dispatch = setup();
    await userEvent.click(screen.getByRole("checkbox", { name: /확정 계획/ }));
    expect(dispatch).toHaveBeenCalledWith({ type: "tier/toggle", tier: 2 });
  });

  it("꺼 둔 등급은 체크가 풀려 있다", () => {
    setup({ tiers: { 1: true, 2: true, 3: false } });
    expect(screen.getByRole("checkbox", { name: /구상/ })).not.toBeChecked();
    expect(screen.getByRole("checkbox", { name: /공사 중/ })).toBeChecked();
  });
});

describe("LayerPanel — 개통 목표 연도 (F14)", () => {
  it("슬라이더 범위는 데이터의 최소~최대 연도이고, 상한이 없으면 최대 연도에 있다", () => {
    setup();
    const slider = screen.getByRole("slider", { name: "개통 목표 연도 상한" });
    expect(slider).toHaveAttribute("min", "2027");
    expect(slider).toHaveAttribute("max", "2031");
    expect(slider).toHaveValue("2031");
    expect(screen.getByText("2031년까지 열리는 구간")).toBeInTheDocument();
  });

  it("상한이 있으면 그 연도와 통과하는 구간 수를 보여 준다", () => {
    setup({ yearMax: 2028 });
    expect(screen.getByRole("slider", { name: "개통 목표 연도 상한" })).toHaveValue("2028");
    expect(screen.getByText("2028년까지 열리는 구간")).toBeInTheDocument();
    // 개통 목표가 적힌 3구간(2027 · 2028-12 · 2031) 가운데 2구간
    expect(screen.getByText(/개통 목표가 적힌 3구간 가운데 2구간/)).toBeInTheDocument();
  });

  it("슬라이더를 움직이면 year/setMax 를 보낸다", () => {
    const dispatch = setup();
    fireEvent.change(screen.getByRole("slider", { name: "개통 목표 연도 상한" }), { target: { value: "2029" } });
    expect(dispatch).toHaveBeenLastCalledWith({ type: "year/setMax", year: 2029 });
  });

  it("슬라이더를 최대 연도로 돌리면 상한을 푼다(null)", () => {
    const dispatch = setup({ yearMax: 2029 });
    fireEvent.change(screen.getByRole("slider", { name: "개통 목표 연도 상한" }), { target: { value: "2031" } });
    expect(dispatch).toHaveBeenLastCalledWith({ type: "year/setMax", year: null });
  });

  it("reducer 에 물리면 슬라이더 값과 문구가 따라 바뀐다", () => {
    render(<Wired />);
    const slider = screen.getByRole("slider", { name: "개통 목표 연도 상한" });
    fireEvent.change(slider, { target: { value: "2027" } });
    expect(slider).toHaveValue("2027");
    expect(slider).toHaveAttribute("aria-valuetext", "2027년까지");
    expect(screen.getByText("2027년까지 열리는 구간")).toBeInTheDocument();
    expect(screen.getByText(/개통 목표가 적힌 3구간 가운데 1구간/)).toBeInTheDocument();
  });

  it("개통 미정 구간 포함 체크박스는 undated/set 을 보낸다", async () => {
    const dispatch = setup();
    const box = screen.getByRole("checkbox", { name: /개통 미정 구간 포함/ });
    expect(box).toBeChecked();
    expect(box).toHaveAccessibleName(/3구간/);
    await userEvent.click(box);
    expect(dispatch).toHaveBeenCalledWith({ type: "undated/set", on: false });
  });

  it("개통 목표가 적힌 구간이 없으면 슬라이더를 그리지 않는다", () => {
    setup({}, null);
    expect(screen.queryByRole("slider")).not.toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: /개통 미정 구간 포함/ })).toBeInTheDocument();
  });
});

describe("LayerPanel — 기존 노선 (F3·F4)", () => {
  it("노선별 체크박스를 색 견본과 함께 그린다", () => {
    setup({ existingOff: ["2호선"] });
    const group = screen.getByRole("group", { name: "기존 노선" });
    expect(within(group).getByRole("checkbox", { name: "1호선" })).toBeChecked();
    expect(within(group).getByRole("checkbox", { name: "2호선" })).not.toBeChecked();
    expect(within(group).getByRole("checkbox", { name: "기타 철도" })).toBeChecked();
    const swatches = group.querySelectorAll("[data-swatch]");
    expect(swatches).toHaveLength(3);
    expect(swatches[0]).toHaveStyle({ backgroundColor: "#2C6FCF" });
  });

  it("노선을 누르면 existing/toggle 을 보낸다", async () => {
    const dispatch = setup();
    await userEvent.click(screen.getByRole("checkbox", { name: "2호선" }));
    expect(dispatch).toHaveBeenCalledWith({ type: "existing/toggle", name: "2호선" });
  });

  it("전부 켜져 있으면 전체 켜기가 체크돼 있고, 누르면 전부 끈다", async () => {
    const dispatch = setup();
    const all = screen.getByRole("checkbox", { name: "전체 켜기" });
    expect(all).toBeChecked();
    expect(all).not.toBePartiallyChecked();
    await userEvent.click(all);
    expect(dispatch).toHaveBeenCalledWith({
      type: "existing/setAll",
      names: ["1호선", "2호선", "기타 철도"],
      on: false,
    });
  });

  it("일부만 켜져 있으면 전체 켜기가 indeterminate 이고, 누르면 전부 켠다", async () => {
    const dispatch = setup({ existingOff: ["1호선"] });
    const all = screen.getByRole("checkbox", { name: "전체 켜기" });
    expect(all).toBePartiallyChecked();
    await userEvent.click(all);
    expect(dispatch).toHaveBeenCalledWith({
      type: "existing/setAll",
      names: ["1호선", "2호선", "기타 철도"],
      on: true,
    });
  });

  it("전부 꺼져 있으면 전체 켜기가 풀려 있다", () => {
    setup({ existingOff: ["1호선", "2호선", "기타 철도"] });
    const all = screen.getByRole("checkbox", { name: "전체 켜기" });
    expect(all).not.toBeChecked();
    expect(all).not.toBePartiallyChecked();
  });

  it("reducer 에 물리면 노선별 → 일부 → 전체 켜기가 이어진다", async () => {
    render(<Wired />);
    const all = screen.getByRole("checkbox", { name: "전체 켜기" });
    await userEvent.click(screen.getByRole("checkbox", { name: "1호선" }));
    expect(screen.getByRole("checkbox", { name: "1호선" })).not.toBeChecked();
    expect(all).toBePartiallyChecked();
    await userEvent.click(all);
    expect(all).toBeChecked();
    expect(all).not.toBePartiallyChecked();
    expect(screen.getByRole("checkbox", { name: "1호선" })).toBeChecked();
    await userEvent.click(all);
    expect(all).not.toBeChecked();
    expect(screen.getByRole("checkbox", { name: "2호선" })).not.toBeChecked();
  });
});

describe("LayerPanel — 접기 (N3)", () => {
  it("넓은 화면에서는 펼친 채 시작하고, 접으면 내용이 사라진다", async () => {
    setup();
    const toggle = screen.getByRole("button", { name: /표시 설정/ });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(screen.getByRole("region", { name: "표시 설정" })).toBeInTheDocument();
    await userEvent.click(toggle);
    expect(screen.getAllByRole("checkbox").length).toBeGreaterThan(0);
  });

  it("휴대폰 폭에서는 접힌 채 시작하고, 펼칠 수 있다", async () => {
    stubMatchMedia(true);
    setup();
    const toggle = screen.getByRole("button", { name: /표시 설정/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    // 접힘은 CSS 가 정한다 — 처음부터 본문을 그리고 좁은 화면에서만 숨겨 깜빡임이 없게 한다
    const body = screen.getByRole("checkbox", { name: "전체 켜기" }).closest('div[class*="max-[720px]:hidden"]');
    expect(body).not.toBeNull();
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("checkbox", { name: "전체 켜기" })).toBeInTheDocument();
  });

  it("키보드로 접고 펼 수 있다", async () => {
    setup();
    const toggle = screen.getByRole("button", { name: /표시 설정/ });
    toggle.focus();
    await userEvent.keyboard("{Enter}");
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await userEvent.keyboard(" ");
    expect(toggle).toHaveAttribute("aria-expanded", "true");
  });
});

describe("LayerPanel — 접근성 · 데이터 원칙", () => {
  it("모든 체크박스·슬라이더·버튼에 접근 가능한 이름이 있다", () => {
    setup();
    const controls = [
      ...screen.getAllByRole("checkbox"),
      ...screen.getAllByRole("slider"),
      ...screen.getAllByRole("button"),
    ];
    expect(controls).toHaveLength(3 + 1 + 1 + 3 + 1 + 1);
    for (const control of controls) expect(control).toHaveAccessibleName();
  });

  it("공정률(%) 숫자를 싣지 않는다", () => {
    setup({ yearMax: 2028 });
    expect(screen.getByRole("region", { name: "표시 설정" }).textContent).not.toMatch(/%|공정/);
  });

  it("변경 표식이 없으면 「이번 변경만 보기」와 수립안 범례를 보이지 않는다 (F19)", () => {
    setup();
    expect(screen.queryByRole("checkbox", { name: /이번 변경만 보기/ })).toBeNull();
    expect(screen.queryByText(/수립안 · 새 구간/)).toBeNull();
  });

  it("변경 표식이 있으면 「이번 변경만 보기」를 보이고 누르면 changed/set 을 보낸다 (F19)", async () => {
    const dispatch = setup({}, RANGE, 2);
    const user = userEvent.setup();
    await user.click(screen.getByRole("checkbox", { name: /이번 변경만 보기/ }));
    expect(dispatch).toHaveBeenCalledWith({ type: "changed/set", on: true });
  });

  it("변경 표식이 있고 onOpenChanges 가 있으면 「변경 목록 보기」를 누르면 그 함수를 부른다 (F18)", async () => {
    const onOpen = vi.fn();
    setup({}, RANGE, 2, onOpen);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "변경 목록 보기" }));
    expect(onOpen).toHaveBeenCalledTimes(1);
  });

  it("변경 표식이 없으면 「변경 목록 보기」를 보이지 않는다", () => {
    setup({}, RANGE, 0, vi.fn());
    expect(screen.queryByRole("button", { name: "변경 목록 보기" })).toBeNull();
  });

  it("변경 표식이 있어도 onOpenChanges 가 없으면 「변경 목록 보기」를 보이지 않는다", () => {
    setup({}, RANGE, 2);
    expect(screen.queryByRole("button", { name: "변경 목록 보기" })).toBeNull();
  });

  it("변경 표식이 있으면 수립안 범례 두 줄을 더한다", () => {
    setup({}, RANGE, 1);
    expect(screen.getByText("수립안 · 새 구간 (고시 전)")).toBeInTheDocument();
    expect(screen.getByText("수립안 · 바뀐 구간")).toBeInTheDocument();
  });
});
