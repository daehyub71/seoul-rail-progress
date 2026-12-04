import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { TEST_DATA } from "@/lib/testdata";

import RailApp from "./RailApp";

// 지도는 jsdom 에서 그리지 않는다 — 껍데기가 상태를 내려주는지만 본다.
vi.mock("next/dynamic", () => ({
  default: () =>
    function MapStub(props: { state: { selectedLineId: string | null; selectedSectionId: string | null } }) {
      return <div data-testid="map">{`${props.state.selectedLineId}/${props.state.selectedSectionId}`}</div>;
    },
}));

describe("RailApp", () => {
  it("제목 · OSM 출처 · 데이터 기준일을 보여 준다 (F9)", () => {
    render(<RailApp data={TEST_DATA} />);
    expect(screen.getByRole("heading", { level: 1, name: "수도권 철도 공사 현황" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "OpenStreetMap" })[0]).toHaveAttribute(
      "href",
      "https://www.openstreetmap.org/copyright",
    );
    expect(screen.getAllByText(/데이터 기준일 2026년 11월 28일/).length).toBeGreaterThan(0);
  });

  it("기본 노선(신안산선)이 데이터에 없으면 공사 중 첫 노선을 골라 둔다", () => {
    render(<RailApp data={TEST_DATA} />);
    expect(screen.getByTestId("map")).toHaveTextContent("garam/null");
    expect(screen.getByText("· 가람선")).toBeInTheDocument();
  });

  it("개통 일정 표에 데이터 기준일(meta.as_of)을 넘긴다", () => {
    render(<RailApp data={{ ...TEST_DATA, meta: { ...TEST_DATA.meta, as_of: "2026-12-05" } }} />);
    expect(screen.getByTestId("timeline-asof")).toHaveTextContent("데이터 기준일 2026년 12월 5일");
  });

  it("노선을 고르면 같은 상태가 지도와 제목에 내려간다", async () => {
    render(<RailApp data={TEST_DATA} />);
    const picker = screen.getByRole("navigation", { name: "신규 노선 고르기" });
    await userEvent.click(within(picker).getByRole("button", { name: "나루선" }));
    expect(screen.getByTestId("map")).toHaveTextContent("naru/naru-1");
    expect(screen.getByText("· 나루선")).toBeInTheDocument();
    expect(screen.getByRole("complementary", { name: "구간 상세" })).toHaveTextContent("나루선");
  });

  it("일정 표에서 구간을 고르면 구간 상세가 열리고, 닫으면 노선은 남는다", async () => {
    render(<RailApp data={TEST_DATA} />);
    expect(screen.queryByRole("complementary", { name: "구간 상세" })).not.toBeInTheDocument();
    const timeline = screen.getByRole("region", { name: "개통 일정" });
    await userEvent.click(within(timeline).getByRole("button", { name: /garam-2 시점/ }));
    expect(screen.getByTestId("map")).toHaveTextContent("garam/garam-2");
    const detail = screen.getByRole("complementary", { name: "구간 상세" });
    expect(detail).toHaveTextContent("확정 계획 · 기본계획 고시 · 개통 목표 2031");
    await userEvent.click(within(detail).getByRole("button", { name: "닫기" }));
    expect(screen.getByTestId("map")).toHaveTextContent("garam/null");
  });

  it("보기 방식 단추로 실제 지도와 도식 노선도를 바꾼다 (F10)", async () => {
    render(<RailApp data={TEST_DATA} />);
    const group = screen.getByRole("group", { name: "보기 방식" });
    const mapButton = within(group).getByRole("button", { name: "실제 지도" });
    const diagramButton = within(group).getByRole("button", { name: "도식 노선도" });
    expect(mapButton).toHaveAttribute("aria-pressed", "true");
    expect(diagramButton).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByTestId("map")).toBeInTheDocument();

    await userEvent.click(diagramButton);
    expect(screen.getByRole("img", { name: "도식 노선도" })).toBeInTheDocument();
    expect(screen.queryByTestId("map")).not.toBeInTheDocument();
    expect(diagramButton).toHaveAttribute("aria-pressed", "true");
    expect(mapButton).toHaveAttribute("aria-pressed", "false");

    await userEvent.click(mapButton);
    expect(screen.getByTestId("map")).toBeInTheDocument();
    expect(screen.queryByRole("img", { name: "도식 노선도" })).not.toBeInTheDocument();
  });

  it("도식 노선도에서도 노선 고르기 · 구간 상세가 같은 상태로 움직인다", async () => {
    render(<RailApp data={TEST_DATA} />);
    await userEvent.click(within(screen.getByRole("group", { name: "보기 방식" })).getByRole("button", { name: "도식 노선도" }));
    const picker = screen.getByRole("navigation", { name: "신규 노선 고르기" });
    await userEvent.click(within(picker).getByRole("button", { name: "나루선" }));
    expect(screen.getByText("· 나루선")).toBeInTheDocument();
    expect(screen.getByRole("complementary", { name: "구간 상세" })).toHaveTextContent("나루선");

    const diagram = screen.getByRole("img", { name: "도식 노선도" });
    await userEvent.click(within(diagram).getByRole("button", { name: /garam-2 시점/ }));
    expect(screen.getByRole("complementary", { name: "구간 상세" })).toHaveTextContent("기본계획 고시 · 개통 목표 2031");
  });

  it("고른 노선의 최근 소식을 구간 상세에 싣고, 도식 보기에서는 '지도 없음' 표시를 달지 않는다", async () => {
    render(<RailApp data={TEST_DATA} />);
    const picker = screen.getByRole("navigation", { name: "신규 노선 고르기" });
    await userEvent.click(within(picker).getByRole("button", { name: /^가람선/ }));
    const news = within(screen.getByRole("complementary", { name: "구간 상세" })).getByRole("list", { name: "최근 소식" });
    expect(within(news).getByRole("link", { name: /가람선 착공 소식/ })).toBeInTheDocument();

    await userEvent.click(within(screen.getByRole("group", { name: "보기 방식" })).getByRole("button", { name: "도식 노선도" }));
    expect(within(screen.getByRole("navigation", { name: "신규 노선 고르기" })).getByRole("button", { name: /^마루선/ })).not.toHaveTextContent("지도 없음");
  });

  describe("변경 소식 (F17~F20)", () => {
    it("기준일이 변경일 60일 안이면 띠가 뜬다", () => {
      render(<RailApp data={TEST_DATA} />);
      expect(screen.getByRole("status", { name: "변경 소식" })).toHaveTextContent("가상 철도망 수립안 공개");
    });

    it("「변경 보기」를 누르면 변경 목록이 구간 상세 자리에 뜬다", async () => {
      render(<RailApp data={TEST_DATA} />);
      const user = userEvent.setup();
      await user.click(screen.getByRole("button", { name: "변경 보기" }));
      expect(screen.getByRole("region", { name: "변경 목록" })).toBeInTheDocument();
      expect(screen.queryByRole("complementary", { name: "구간 상세" })).toBeNull();
    });

    it("변경 목록에서 구간 항목을 누르면 구간 상세가 뜨고, 상세를 닫으면 목록으로 돌아온다", async () => {
      render(<RailApp data={TEST_DATA} />);
      const user = userEvent.setup();
      await user.click(screen.getByRole("button", { name: "변경 보기" }));
      await user.click(screen.getByRole("button", { name: /가람선 · 마 연장/ }));
      expect(screen.getByRole("complementary", { name: "구간 상세" })).toBeInTheDocument();
      expect(screen.queryByRole("region", { name: "변경 목록" })).toBeNull();

      await user.click(within(screen.getByRole("complementary", { name: "구간 상세" })).getByRole("button", { name: "닫기" }));
      expect(screen.getByRole("region", { name: "변경 목록" })).toBeInTheDocument();
    });

    it("구간 상세가 열려 있어도 「변경 보기」는 상세를 닫고 변경 목록을 연다", async () => {
      render(<RailApp data={TEST_DATA} />);
      const user = userEvent.setup();
      await user.click(within(screen.getByRole("region", { name: "개통 일정" })).getByRole("button", { name: /garam-2 시점/ }));
      expect(screen.getByRole("complementary", { name: "구간 상세" })).toBeInTheDocument();
      await user.click(screen.getByRole("button", { name: "변경 보기" }));
      expect(screen.getByRole("region", { name: "변경 목록" })).toBeInTheDocument();
      expect(screen.queryByRole("complementary", { name: "구간 상세" })).toBeNull();
    });

    it("띠를 닫은 뒤에도 표시 설정의 「변경 목록 보기」로 변경 목록이 열린다", async () => {
      render(<RailApp data={TEST_DATA} />);
      const user = userEvent.setup();
      await user.click(screen.getByRole("button", { name: "변경 소식 닫기" }));
      expect(screen.queryByRole("status", { name: "변경 소식" })).toBeNull();
      await user.click(screen.getByRole("button", { name: "변경 목록 보기" }));
      expect(screen.getByRole("region", { name: "변경 목록" })).toBeInTheDocument();
    });

    it("표시 설정의 「변경 목록 보기」는 열린 구간 상세를 닫고 목록을 연다", async () => {
      render(<RailApp data={TEST_DATA} />);
      const user = userEvent.setup();
      await user.click(within(screen.getByRole("region", { name: "개통 일정" })).getByRole("button", { name: /garam-2 시점/ }));
      await user.click(screen.getByRole("button", { name: "변경 목록 보기" }));
      expect(screen.getByRole("region", { name: "변경 목록" })).toBeInTheDocument();
      expect(screen.queryByRole("complementary", { name: "구간 상세" })).toBeNull();
    });

    it("기준일이 변경일에서 60일을 넘으면 띠가 없다", () => {
      render(<RailApp data={{ ...TEST_DATA, buildDate: "2027-03-01" }} />);
      expect(screen.queryByRole("status", { name: "변경 소식" })).toBeNull();
    });
  });
});
