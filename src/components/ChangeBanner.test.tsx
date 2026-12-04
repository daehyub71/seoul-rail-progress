import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { TEST_CHANGES } from "@/lib/testdata";

import ChangeBanner from "./ChangeBanner";

const SET = TEST_CHANGES.sets[0];

describe("ChangeBanner", () => {
  it("날짜 · 제목 · 고시 전 표식 · 묶음 개수를 보여 준다 (F17)", () => {
    render(<ChangeBanner set={SET} onOpen={vi.fn()} />);
    const banner = screen.getByRole("status", { name: "변경 소식" });
    expect(banner).toHaveTextContent("2026-12-04");
    expect(banner).toHaveTextContent("가상 철도망 수립안 공개");
    expect(banner.querySelector('.chg-badge[data-kind="draft"]')).toHaveTextContent("고시 전");
    expect(banner.querySelector('.chg-badge[data-kind="new"]')).toHaveTextContent("NEW 새 구간 1");
    expect(banner.querySelector('.chg-badge[data-kind="changed"]')).toHaveTextContent("바뀜 1");
    expect(banner.querySelector('.chg-badge[data-kind="candidate"]')).toHaveTextContent("구간 미정 1");
  });

  it("숫자는 사업 수가 아니라 구간 수로 센다 — 한 사업의 구간이 여럿이어도 NEW 는 구간 개수", () => {
    const set = {
      ...SET,
      items: [
        { ...SET.items[0] },
        { ...SET.items[0], label: "같은 사업의 다른 구간", section_id: "garam-2" },
      ],
    };
    render(<ChangeBanner set={set} onOpen={vi.fn()} />);
    expect(document.querySelector('.chg-badge[data-kind="new"]')).toHaveTextContent("NEW 새 구간 2");
  });

  it("구간 미정 표식은 새 사업 가운데 구간을 싣지 못한 것이 있을 때만 단다", () => {
    const set = { ...SET, items: [SET.items[0]] };
    render(<ChangeBanner set={set} onOpen={vi.fn()} />);
    expect(document.querySelector('.chg-badge[data-kind="candidate"]')).toBeNull();
  });

  it("바뀜이 0 이면 바뀜 표식을 달지 않고, 확정 묶음이면 고시 전 표식도 없다", () => {
    const set = { ...SET, status: "final" as const, items: [SET.items[0]] };
    render(<ChangeBanner set={set} onOpen={vi.fn()} />);
    expect(document.querySelector('.chg-badge[data-kind="changed"]')).toBeNull();
    expect(document.querySelector('.chg-badge[data-kind="draft"]')).toBeNull();
  });

  it("「변경 보기」를 누르면 onOpen 을 부른다", () => {
    const onOpen = vi.fn();
    render(<ChangeBanner set={SET} onOpen={onOpen} />);
    fireEvent.click(screen.getByRole("button", { name: "변경 보기" }));
    expect(onOpen).toHaveBeenCalledTimes(1);
  });

  it("「닫기」를 누르면 띠가 사라진다", () => {
    render(<ChangeBanner set={SET} onOpen={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "변경 소식 닫기" }));
    expect(screen.queryByRole("status", { name: "변경 소식" })).toBeNull();
  });
});
