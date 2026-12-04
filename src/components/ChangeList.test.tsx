import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { createLayerState, type LayerAction } from "@/lib/layers";
import { TEST_CHANGES } from "@/lib/testdata";

import ChangeList from "./ChangeList";

const SET = TEST_CHANGES.sets[0];

function setup(onClose = vi.fn()) {
  const dispatch = vi.fn<(action: LayerAction) => void>();
  render(
    <ChangeList set={SET} state={createLayerState({ selectedSectionId: "garam-3" })} dispatch={dispatch} onClose={onClose} />,
  );
  return { dispatch, onClose };
}

describe("ChangeList", () => {
  it("제목 · 날짜 · 고시 전 표식을 머리에 보여 준다", () => {
    setup();
    expect(screen.getByRole("heading", { level: 2, name: "가상 철도망 수립안 공개" })).toBeInTheDocument();
    expect(screen.getByText("2026-12-04")).toBeInTheDocument();
    expect(screen.getByText("고시 전", { selector: ".chg-badge" })).toBeInTheDocument();
  });

  it("묶음 순서대로 소제목을 달고, 구간이 있는 새 사업은 단추로 준다 (F18)", () => {
    setup();
    const newGroup = screen.getByText("새로 생김").closest("section") as HTMLElement;
    expect(newGroup.querySelector('[data-kind="new"]')).toHaveTextContent("NEW");
    const garamButton = within(newGroup).getByRole("button", { name: /가람선 · 마 연장/ });
    expect(garamButton).toHaveAttribute("aria-current", "true");
    expect(within(newGroup).getByText("마역까지 연장 (1단계)")).toBeInTheDocument();
    // 구간이 없는 항목은 단추가 아니고 「구간 미정」을 덧붙인다
    expect(within(newGroup).queryByRole("button", { name: /하늘선/ })).toBeNull();
    expect(within(newGroup).getByText("하늘선")).toBeInTheDocument();
    expect(within(newGroup).getByText("구간 미정")).toBeInTheDocument();
  });

  it("범위 · 이름이 바뀐 항목과 빠짐 · 추가검토 묶음을 보여 준다", () => {
    setup();
    expect(screen.getByText("범위 · 이름이 바뀜")).toBeInTheDocument();
    const changedGroup = screen.getByText("범위 · 이름이 바뀜").closest("section") as HTMLElement;
    expect(within(changedGroup).getAllByText("마루선 · 가 ~ 마").length).toBeGreaterThan(0);
    expect(screen.getAllByText("빠짐").length).toBeGreaterThan(0);
    expect(screen.getByText("추가검토 (계획 반영 아님)")).toBeInTheDocument();
  });

  it("구간 항목을 누르면 section/select 를 보낸다", () => {
    const { dispatch } = setup();
    fireEvent.click(screen.getByRole("button", { name: /마루선 · 가 ~ 마/ }));
    expect(dispatch).toHaveBeenCalledWith({ type: "section/select", lineId: "maru", sectionId: "maru-1" });
  });

  it("출처 링크는 새 탭으로 열고, 「닫기」는 onClose 를 부른다", () => {
    const { onClose } = setup();
    const link = screen.getByRole("link", { name: /가상 공청회 자료/ });
    expect(link).toHaveAttribute("href", "https://example.com/plan");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    fireEvent.click(screen.getByRole("button", { name: "변경 목록 닫기" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
