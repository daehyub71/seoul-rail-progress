import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { createLayerState, type LayerAction, type LayerState } from "@/lib/layers";
import { flattenSections } from "@/lib/lines";
import { TEST_LINES } from "@/lib/testdata";
import type { ChangeMark, FlatSection } from "@/lib/types";

import OpeningTimeline from "./OpeningTimeline";

const SECTIONS = flattenSections(TEST_LINES);

/** 일정 표를 그리고 dispatch 를 돌려준다. */
function setup(state: LayerState = createLayerState(), asOf?: string) {
  const dispatch = vi.fn<(action: LayerAction) => void>();
  render(<OpeningTimeline sections={SECTIONS} state={state} dispatch={dispatch} asOf={asOf} />);
  return { dispatch };
}

const region = () => screen.getByRole("region", { name: "개통 일정" });
/** 머리 줄을 뺀 본문 줄. */
const bodyRows = () => within(region()).getAllByRole("row").slice(1);

describe("OpeningTimeline", () => {
  it("머리 줄은 개통 목표 | 노선 | 구간 | 등급 | 단계", () => {
    setup();
    const headers = within(region()).getAllByRole("columnheader");
    expect(headers.map((header) => header.textContent)).toEqual(["개통 목표", "노선", "구간", "등급", "단계"]);
  });

  it("전 구간을 개통 목표 순으로 늘어놓는다 — 미정은 뒤 (F15)", () => {
    setup();
    const rows = bodyRows();
    expect(rows).toHaveLength(6);
    expect(rows.map((row) => row.getAttribute("data-section-id"))).toEqual([
      "naru-1", // 2027
      "garam-1", // 2028-12
      "garam-2", // 2031
      "garam-3", // 미정 — 아래로는 원래 순서
      "naru-2",
      "maru-1",
    ]);
  });

  it("한 줄에 개통 목표 · 노선 · 구간 · 등급 · 단계가 있다", () => {
    setup();
    const cells = within(bodyRows()[1]).getAllByRole("cell");
    expect(cells).toHaveLength(5);
    expect(cells[0]).toHaveTextContent("2028년 12월");
    expect(cells[1]).toHaveTextContent("가람선");
    expect(cells[2]).toHaveTextContent("garam-1 시점 ~ garam-1 종점");
    expect(cells[3]).toHaveTextContent("공사 중");
    expect(within(cells[3]).getByText("공사 중")).toHaveAttribute("data-tier", "1");
    expect(cells[4]).toHaveTextContent("착공·공사");
    expect(within(bodyRows()[3]).getAllByRole("cell")[0]).toHaveTextContent("미정");
  });

  it("시점과 종점이 같으면 이름을 하나만 적는다", () => {
    const dispatch = vi.fn();
    const flat = { ...SECTIONS[0], section: { ...SECTIONS[0].section, from: "하나역", to: "하나역" } };
    render(<OpeningTimeline sections={[flat]} state={createLayerState()} dispatch={dispatch} />);
    const cell = within(bodyRows()[0]).getAllByRole("cell")[2];
    expect(cell).toHaveTextContent("하나역");
    expect(cell).not.toHaveTextContent("~");
  });

  it("줄을 누르면 그 구간을 고른다", async () => {
    const { dispatch } = setup();
    await userEvent.click(within(bodyRows()[2]).getAllByRole("cell")[1]); // 노선 칸
    expect(dispatch).toHaveBeenCalledTimes(1);
    expect(dispatch).toHaveBeenCalledWith({ type: "section/select", lineId: "garam", sectionId: "garam-2" });
  });

  it("줄의 버튼을 눌러도 한 번만 고른다", async () => {
    const { dispatch } = setup();
    await userEvent.click(within(region()).getByRole("button", { name: /naru-2 시점/ }));
    expect(dispatch).toHaveBeenCalledTimes(1);
    expect(dispatch).toHaveBeenCalledWith({ type: "section/select", lineId: "naru", sectionId: "naru-2" });
  });

  it("Enter 로 그 구간을 고른다", async () => {
    const { dispatch } = setup();
    within(region()).getByRole("button", { name: /maru-1 시점/ }).focus();
    await userEvent.keyboard("{Enter}");
    expect(dispatch).toHaveBeenCalledTimes(1);
    expect(dispatch).toHaveBeenCalledWith({ type: "section/select", lineId: "maru", sectionId: "maru-1" });
  });

  it("필터에 걸러진 줄은 흐리게 하되 숨기지 않는다 — 등급", () => {
    setup(createLayerState({ tiers: { 1: true, 2: true, 3: false } }));
    const rows = bodyRows();
    expect(rows).toHaveLength(6);
    const dimmed = rows.filter((row) => row.getAttribute("data-dimmed") === "true");
    expect(dimmed.map((row) => row.getAttribute("data-section-id"))).toEqual(["garam-3", "maru-1"]);
    expect(within(dimmed[0]).getByText("표시 설정에서 걸러짐")).toBeInTheDocument();
    expect(within(rows[0]).queryByText("표시 설정에서 걸러짐")).not.toBeInTheDocument();
  });

  it("필터에 걸러진 줄은 흐리게 — 연도 상한과 미정 제외", () => {
    setup(createLayerState({ yearMax: 2028, includeUndated: false }));
    const dimmed = bodyRows().filter((row) => row.getAttribute("data-dimmed") === "true");
    expect(dimmed.map((row) => row.getAttribute("data-section-id"))).toEqual([
      "garam-2", "garam-3", "naru-2", "maru-1",
    ]);
  });

  it("걸러진 줄도 고를 수 있다", async () => {
    const { dispatch } = setup(createLayerState({ tiers: { 1: true, 2: true, 3: false } }));
    await userEvent.click(within(region()).getByRole("button", { name: /maru-1 시점/ }));
    expect(dispatch).toHaveBeenCalledWith({ type: "section/select", lineId: "maru", sectionId: "maru-1" });
  });

  it("고른 구간의 줄을 표시한다", () => {
    setup(createLayerState({ selectedLineId: "garam", selectedSectionId: "garam-2" }));
    const current = bodyRows().filter((row) => row.getAttribute("aria-current") === "true");
    expect(current.map((row) => row.getAttribute("data-section-id"))).toEqual(["garam-2"]);
  });

  it("표는 자체 가로 스크롤 상자 안에 있다", () => {
    setup();
    const box = within(region()).getByTestId("timeline-scroll");
    expect(box).toHaveClass("overflow-x-auto");
    expect(within(box).getByRole("table")).toBeInTheDocument();
  });

  it("요약 한 줄 — 개통 목표가 공식 자료에 있는 구간 N / 전체 M", () => {
    setup();
    expect(within(region()).getByTestId("timeline-summary")).toHaveTextContent(
      "개통 목표가 공식 자료에 있는 구간 3 / 전체 6",
    );
  });

  it("데이터 기준일을 받으면 그대로 적는다", () => {
    setup(createLayerState(), "2026-11-28");
    expect(within(region()).getByTestId("timeline-asof")).toHaveTextContent("데이터 기준일 2026년 11월 28일");
  });

  it("데이터 기준일을 받지 못하면 구간 기준일 가운데 가장 늦은 것을 적는다", () => {
    setup();
    expect(within(region()).getByTestId("timeline-asof")).toHaveTextContent("구간 기준일 2026년 9월까지");
  });

  it("OSM 출처 표기 (ODbL)", () => {
    setup();
    const credit = within(region()).getByTestId("timeline-osm");
    expect(credit).toHaveTextContent("© OpenStreetMap 기여자");
    expect(credit).toHaveTextContent("ODbL");
    expect(within(credit).getByRole("link", { name: "OpenStreetMap" })).toHaveAttribute(
      "href",
      "https://www.openstreetmap.org/copyright",
    );
  });

  it("공정률 숫자(%)를 쓰지 않는다", () => {
    setup();
    expect(region().textContent).not.toMatch(/%|공정률/);
  });

  it("구간이 하나도 없으면 빈 표 대신 안내를 적는다", () => {
    render(<OpeningTimeline sections={[]} state={createLayerState()} dispatch={vi.fn()} />);
    expect(within(region()).queryByRole("table")).not.toBeInTheDocument();
    expect(region()).toHaveTextContent("실을 구간이 없습니다");
  });
});

describe("OpeningTimeline 변경 표식 (F19)", () => {
  function renderWith(sections: FlatSection[]) {
    render(<OpeningTimeline sections={sections} state={createLayerState()} dispatch={vi.fn()} />);
  }

  it("바뀐 구간의 줄에 글자 표식을 노선·구간 이름 옆에 붙인다", () => {
    const marked = flattenSections(TEST_LINES, new Map<string, ChangeMark>([["garam-1", "new"]]));
    renderWith(marked);
    const row = document.querySelector('tr[data-section-id="garam-1"]');
    expect(row?.querySelector('.chg-badge[data-kind="new"]')).toHaveTextContent("NEW");
  });

  it("바뀜 표식은 바뀜 글자로 붙인다", () => {
    const marked = flattenSections(TEST_LINES, new Map<string, ChangeMark>([["naru-1", "changed"]]));
    renderWith(marked);
    const row = document.querySelector('tr[data-section-id="naru-1"]');
    expect(row?.querySelector('.chg-badge[data-kind="changed"]')).toHaveTextContent("바뀜");
  });

  it("수립안(draft) 구간에는 수립안 글자 표식을 붙인다", () => {
    const draft = SECTIONS.map((flat) =>
      flat.section.id === "garam-1"
        ? { ...flat, section: { ...flat.section, plan_status: "draft" as const } }
        : flat,
    );
    renderWith(draft);
    const row = document.querySelector('tr[data-section-id="garam-1"]');
    expect(row?.querySelector('.chg-badge[data-kind="draft"]')).toHaveTextContent("수립안");
  });

  it("표식이 없는 구간에는 글자 표식이 없다", () => {
    renderWith(SECTIONS);
    expect(document.querySelector(".chg-badge")).toBeNull();
  });
});

