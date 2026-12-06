import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { createLayerState, type LayerAction, type LayerState } from "@/lib/layers";
import { TEST_CHANGES, TEST_LINES, makeSection } from "@/lib/testdata";
import { changesOfSection } from "@/lib/changes";
import type { Line, NewsItem } from "@/lib/types";

import SectionDetail from "./SectionDetail";

const GARAM = TEST_LINES[0];
const NARU = TEST_LINES[1];
const MARU = TEST_LINES[2];

/** 상세를 그리고 dispatch 를 돌려준다. */
function setup(
  line: Line | null,
  sectionId: string | null,
  state: LayerState = createLayerState(),
  news: NewsItem[] = [],
) {
  const dispatch = vi.fn<(action: LayerAction) => void>();
  const view = render(
    <SectionDetail line={line} sectionId={sectionId} state={state} dispatch={dispatch} news={news} />,
  );
  return { dispatch, ...view };
}

const detail = () => screen.getByRole("complementary", { name: "구간 상세" });

describe("SectionDetail", () => {
  it("고른 구간이 없으면 아무것도 그리지 않는다", () => {
    const { container } = setup(GARAM, null);
    expect(container).toBeEmptyDOMElement();
  });

  it("노선이 없거나 구간 id 가 그 노선에 없으면 아무것도 그리지 않는다", () => {
    expect(setup(null, "garam-1").container).toBeEmptyDOMElement();
    expect(setup(GARAM, "naru-1").container).toBeEmptyDOMElement();
  });

  it("노선 이름 · 구간 · 종류 · 등급 · 단계 · 개통 목표 · 기준일을 보여 준다 (F7)", () => {
    setup(GARAM, "garam-2");
    expect(within(detail()).getByRole("heading", { level: 2, name: "가람선" })).toBeInTheDocument();
    expect(within(detail()).getByTestId("section-range")).toHaveTextContent("garam-2 시점 ~ garam-2 종점");
    expect(within(detail()).getByTestId("section-kind")).toHaveTextContent("광역철도");
    expect(detail()).toHaveTextContent("확정 계획 · 기본계획 고시 · 개통 목표 2031");
    expect(detail()).toHaveTextContent("기준일 2026년 9월");
  });

  it("개통 목표가 없으면 미정이라고 적는다", () => {
    setup(GARAM, "garam-3");
    expect(detail()).toHaveTextContent("구상 · 계획 반영 · 개통 목표 미정");
  });

  it("시점과 종점이 같으면 이름을 하나만 적는다", () => {
    const line: Line = {
      id: "dan",
      name: "단선",
      videos: [],
      sections: [makeSection("dan-1", 5, "2028", { from: "하나역", to: "하나역" })],
    };
    setup(line, "dan-1");
    const range = within(detail()).getByTestId("section-range");
    expect(range).toHaveTextContent("하나역");
    expect(range).not.toHaveTextContent("~");
  });

  it("등급 배지는 등급마다 다른 테두리 표식을 가진다 (N4)", () => {
    const first = setup(GARAM, "garam-1");
    expect(within(detail()).getByTestId("tier-badge")).toHaveAttribute("data-tier", "1");
    expect(within(detail()).getByTestId("tier-badge")).toHaveTextContent("공사 중");
    expect(within(detail()).getByTestId("tier-badge")).toHaveClass("tier-tag");
    first.unmount();
    const second = setup(GARAM, "garam-2");
    expect(within(detail()).getByTestId("tier-badge")).toHaveAttribute("data-tier", "2");
    second.unmount();
    setup(GARAM, "garam-3");
    expect(within(detail()).getByTestId("tier-badge")).toHaveAttribute("data-tier", "3");
  });

  it("7단계 진행 표시 — 지난 단계 · 지금 단계 · 남은 단계 (F12)", () => {
    setup(GARAM, "garam-1"); // 5단계
    const steps = within(within(detail()).getByRole("list", { name: "7단계 진행" })).getAllByRole("listitem");
    expect(steps).toHaveLength(7);
    expect(steps.map((step) => step.getAttribute("data-state"))).toEqual([
      "done", "done", "done", "done", "current", "todo", "todo",
    ]);
    expect(steps[4]).toHaveAttribute("aria-current", "step");
    expect(steps[4]).toHaveTextContent("착공·공사");
    expect(steps.filter((step) => step.hasAttribute("aria-current"))).toHaveLength(1);
    expect(steps[0]).toHaveTextContent("계획 반영");
    expect(steps[6]).toHaveTextContent("개통");
  });

  it("출처 링크는 새 탭으로 열리고 제목과 도메인을 보여 준다", () => {
    const line: Line = {
      id: "src",
      name: "출처선",
      videos: [],
      sections: [
        makeSection("src-1", 4, null, {
          sources: [
            { title: "기본계획 고시", url: "https://www.molit.go.kr/a/b?c=1" },
            { title: "보도자료", url: "https://news.seoul.go.kr/x" },
          ],
        }),
      ],
    };
    setup(line, "src-1");
    const list = within(detail()).getByRole("list", { name: "출처" });
    const links = within(list).getAllByRole("link");
    expect(links).toHaveLength(2);
    expect(links[0]).toHaveAttribute("href", "https://www.molit.go.kr/a/b?c=1");
    expect(links[0]).toHaveAttribute("target", "_blank");
    expect(links[0].getAttribute("rel")).toContain("noopener");
    expect(links[0]).toHaveTextContent("기본계획 고시");
    expect(within(list).getByText("molit.go.kr")).toBeInTheDocument();
    expect(within(list).getByText("news.seoul.go.kr")).toBeInTheDocument();
  });

  it("같은 노선의 구간을 개통 목표 순으로 늘어놓고, 누르면 그 구간을 고른다", async () => {
    const line: Line = {
      ...GARAM,
      sections: [GARAM.sections[2], GARAM.sections[1], GARAM.sections[0]], // 미정 · 2031 · 2028-12
    };
    const { dispatch } = setup(line, "garam-1");
    const list = within(detail()).getByRole("list", { name: "가람선의 구간" });
    const buttons = within(list).getAllByRole("button");
    expect(buttons.map((button) => button.textContent)).toEqual([
      expect.stringContaining("garam-1 시점"),
      expect.stringContaining("garam-2 시점"),
      expect.stringContaining("garam-3 시점"),
    ]);
    expect(buttons[0]).toHaveAttribute("aria-current", "true");
    expect(buttons[1]).not.toHaveAttribute("aria-current");
    expect(buttons[1]).toHaveTextContent("2031");
    expect(buttons[2]).toHaveTextContent("미정");
    await userEvent.click(buttons[1]);
    expect(dispatch).toHaveBeenCalledWith({ type: "section/select", lineId: "garam", sectionId: "garam-2" });
  });

  it("선형 상태 안내 — osm-line · none 일 때만", () => {
    const first = setup(NARU, "naru-1");
    expect(detail()).toHaveTextContent("이 노선은 구간별로 나눠 그리지 못했습니다");
    first.unmount();
    const second = setup(MARU, "maru-1");
    expect(detail()).toHaveTextContent("지도에 그릴 선형이 아직 없습니다");
    second.unmount();
    setup(GARAM, "garam-1");
    expect(within(detail()).queryByTestId("geometry-note")).not.toBeInTheDocument();
  });

  it("선형 일부(osm-partial)면 일부만 있다고 밝히고, 점 구간(point)은 역 표식으로만 그린다", () => {
    const partial = makeSection("pl-1", 5, "2028", { geometry_kind: "osm-partial", osm_name: "부분" });
    const point = makeSection("pl-2", 5, null, { geometry_kind: "point", from: "예역", to: "예역" });
    const line: Line = { id: "pl", name: "부분선", videos: [], sections: [partial, point] };
    const first = setup(line, "pl-1");
    expect(detail()).toHaveTextContent("선형 일부만 있습니다");
    first.unmount();
    setup(line, "pl-2");
    expect(detail()).toHaveTextContent("역 표식");
  });

  it("개략 선형이면 개략임을 밝힌다 (F8)", () => {
    const line: Line = {
      id: "ap",
      name: "개략선",
      videos: [],
      sections: [makeSection("ap-1", 3, null, { geometry_kind: "approx" })],
    };
    setup(line, "ap-1");
    expect(within(detail()).getByTestId("geometry-note")).toHaveTextContent("개략");
  });

  it("관련 영상 — 제목 · 채널 · 게시일, 새 탭 (F11)", () => {
    setup(GARAM, "garam-1");
    const list = within(detail()).getByRole("list", { name: "관련 영상" });
    const link = within(list).getByRole("link", { name: /가람선 영상/ });
    expect(link).toHaveAttribute("href", "https://example.com/v1");
    expect(link).toHaveAttribute("target", "_blank");
    expect(list).toHaveTextContent("채널");
    expect(list).toHaveTextContent("2026년 10월 1일");
  });

  it("영상이 없으면 그 영역을 그리지 않는다", () => {
    setup(NARU, "naru-1");
    expect(within(detail()).queryByText("관련 영상")).not.toBeInTheDocument();
    expect(within(detail()).queryByRole("list", { name: "관련 영상" })).not.toBeInTheDocument();
  });

  it("가까운 기존 역 — 환승역이라고 단정하지 않고, 노선 이름을 기존 노선 이름으로 바꿔 보여 준다", () => {
    setup(GARAM, "garam-1");
    expect(within(detail()).getByRole("heading", { name: "선형 가까이에 있는 기존 역" })).toBeInTheDocument();
    const list = within(detail()).getByRole("list", { name: "선형 가까이에 있는 기존 역" });
    expect(list).toHaveTextContent("다솔");
    expect(within(list).getByRole("button", { name: /1호선/ })).toBeInTheDocument(); // 경부선 → 1호선
    expect(within(list).getByRole("button", { name: /2호선/ })).toBeInTheDocument();
    expect(detail()).not.toHaveTextContent(/환승역(?!으로 확정된 것은 아닙니다)/);
  });

  it("가까운 역의 노선을 누르면 꺼져 있던 기존 노선을 켠다 (F6)", async () => {
    const { dispatch } = setup(GARAM, "garam-1", createLayerState({ existingOff: ["1호선"] }));
    const list = within(detail()).getByRole("list", { name: "선형 가까이에 있는 기존 역" });
    const off = within(list).getByRole("button", { name: /1호선/ });
    const on = within(list).getByRole("button", { name: /2호선/ });
    expect(off).toHaveAttribute("aria-pressed", "false");
    expect(on).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(off);
    expect(dispatch).toHaveBeenCalledWith({ type: "existing/set", name: "1호선", on: true });
  });

  it("기존 노선 이름을 모르는 표기는 버튼 없이 글자로만 적고, 같은 노선은 한 번만 적는다", () => {
    const line: Line = {
      id: "nb",
      name: "근처선",
      videos: [],
      sections: [
        makeSection("nb-1", 5, null, {
          nearby_stations: [{ station: "모름", lines: ["없는선", "경부선", "경인선"] }],
        }),
      ],
    };
    setup(line, "nb-1");
    const list = within(detail()).getByRole("list", { name: "선형 가까이에 있는 기존 역" });
    expect(within(list).getAllByRole("button")).toHaveLength(1); // 경부선·경인선 → 1호선 한 번
    expect(list).toHaveTextContent("없는선");
  });

  it("위치 미정 경유지는 노선도 이름 · 「위치 미정」 표식 · 임시 위치 설명을 보인다", () => {
    const line: Line = {
      id: "ud",
      name: "미정선",
      videos: [],
      sections: [
        makeSection("ud-1", 1, null, {
          plan_status: "draft",
          nearby_stations: [{ station: "청라국제도시", lines: ["공항철도 1호선"], position: "undecided", plan_name: "청라" }],
        }),
      ],
    };
    setup(line, "ud-1");
    const list = within(detail()).getByRole("list", { name: "선형 가까이에 있는 기존 역" });
    expect(list).toHaveTextContent("청라");
    expect(within(list).getByText("위치 미정")).toBeInTheDocument();
    expect(detail()).toHaveTextContent(
      "수립안 노선도에는 '청라'로만 나와 정확한 역 위치는 정해지지 않았습니다. 지도는 기존 청라국제도시역 근처에 임시로 그렸습니다.",
    );
  });

  it("가까운 기존 역이 없으면 그 영역을 그리지 않는다", () => {
    setup(GARAM, "garam-2");
    expect(within(detail()).queryByText("선형 가까이에 있는 기존 역")).not.toBeInTheDocument();
  });

  it("닫기 버튼과 Escape 는 구간만 비운다", async () => {
    const { dispatch } = setup(GARAM, "garam-1");
    await userEvent.click(within(detail()).getByRole("button", { name: "닫기" }));
    expect(dispatch).toHaveBeenCalledWith({ type: "section/clear" });
    fireEvent.keyDown(detail(), { key: "Escape" });
    expect(dispatch).toHaveBeenCalledTimes(2);
    expect(dispatch).toHaveBeenLastCalledWith({ type: "section/clear" });
    // 초점이 패널 밖(지도 등)에 있어도 Escape 로 닫힌다
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(dispatch).toHaveBeenCalledTimes(3);
  });

  it("공정률 숫자(%)를 쓰지 않는다", () => {
    setup(GARAM, "garam-1");
    expect(detail().textContent).not.toMatch(/%|공정률/);
  });

  describe("최근 소식 (F16)", () => {
    const item = (n: number, extra: Partial<NewsItem> = {}): NewsItem => ({
      title: `가람선 소식 ${n}`,
      url: `https://example.com/news/${n}`,
      publisher: "가람뉴스",
      published: "2026-11-27",
      collected: "2026-11-28",
      ...extra,
    });

    it("제목 링크(새 탭) · 출처 · 게시일을 보여 주고, 설명 한 줄을 붙인다", () => {
      setup(GARAM, "garam-1", createLayerState(), [item(1)]);
      const list = within(detail()).getByRole("list", { name: "최근 소식" });
      const link = within(list).getByRole("link", { name: /가람선 소식 1/ });
      expect(link).toHaveAttribute("href", "https://example.com/news/1");
      expect(link).toHaveAttribute("target", "_blank");
      expect(link).toHaveAttribute("rel", "noopener noreferrer");
      expect(link).toHaveTextContent("(새 탭)");
      expect(list).toHaveTextContent("가람뉴스 · 2026년 11월 27일");
      expect(within(detail()).getByText("자동으로 모은 참고 링크입니다. 단계·개통 목표의 근거가 아닙니다.")).toBeInTheDocument();
    });

    it("소식이 없으면 제목도 목록도 설명도 그리지 않는다", () => {
      setup(GARAM, "garam-1", createLayerState(), []);
      expect(within(detail()).queryByText("최근 소식")).not.toBeInTheDocument();
      expect(within(detail()).queryByText(/자동으로 모은 참고 링크/)).not.toBeInTheDocument();
    });

    it("최대 5건만 보여 준다", () => {
      setup(GARAM, "garam-1", createLayerState(), [1, 2, 3, 4, 5, 6, 7].map((n) => item(n)));
      const list = within(detail()).getByRole("list", { name: "최근 소식" });
      expect(within(list).getAllByRole("listitem")).toHaveLength(5);
    });

    it("제목에 진행률(%)이 들어간 소식은 그리지 않는다", () => {
      setup(GARAM, "garam-1", createLayerState(), [item(1, { title: "공정률 45.5 % 달성" }), item(2)]);
      expect(within(detail()).queryByText(/45\.5/)).not.toBeInTheDocument();
      expect(within(detail()).getByRole("link", { name: /가람선 소식 2/ })).toBeInTheDocument();
    });

    it("출처 이름이 비어 있으면 게시일만 보여 준다", () => {
      setup(GARAM, "garam-1", createLayerState(), [item(1, { publisher: "" })]);
      const list = within(detail()).getByRole("list", { name: "최근 소식" });
      expect(list).toHaveTextContent("2026년 11월 27일");
      expect(list).not.toHaveTextContent("·");
    });

    it("관련 영상 블록 위에 놓인다", () => {
      setup(GARAM, "garam-1", createLayerState(), [item(1)]);
      const news = within(detail()).getByRole("list", { name: "최근 소식" });
      const videos = within(detail()).getByRole("list", { name: "관련 영상" });
      expect(news.compareDocumentPosition(videos) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    });
  });

  it("수립안(plan_status=draft) 구간이면 고시 전 표식과 안내 한 줄을 보여 준다", () => {
    const draftLine = { ...GARAM, sections: [makeSection("garam-d", 1, null, { plan_status: "draft" })] };
    setup(draftLine, "garam-d");
    expect(detail()).toHaveTextContent("5차 수립안 · 고시 전");
    expect(screen.getByText(/공청회에서 공개된 수립안입니다/)).toBeInTheDocument();
  });

  it("수립안이 아니면 고시 전 안내를 그리지 않는다", () => {
    setup(GARAM, "garam-1");
    expect(screen.queryByText("5차 수립안 · 고시 전")).toBeNull();
  });

  it("변경 내역이 있으면 「이전 → 이후」 상자를 그린다 (F20)", () => {
    const changes = changesOfSection(TEST_CHANGES, "maru-1");
    const dispatch = vi.fn<(action: LayerAction) => void>();
    render(
      <SectionDetail
        line={MARU}
        sectionId="maru-1"
        state={createLayerState()}
        dispatch={dispatch}
        news={[]}
        changes={changes}
      />,
    );
    const box = screen.getByRole("list", { name: "이전 이후" });
    expect(within(box).getByText("바뀜")).toBeInTheDocument();
    expect(within(box).getByText("이전")).toBeInTheDocument();
    expect(within(box).getByText("옛 마루선 · 가 ~ 나")).toBeInTheDocument();
    expect(within(box).getByText("이후")).toBeInTheDocument();
    expect(within(box).getByText("이름과 범위가 바뀜")).toBeInTheDocument();
    expect(within(box).getByText(/가상 철도망 수립안 공개/)).toBeInTheDocument();
  });

  it("변경 내역이 없으면 「이전 → 이후」 상자를 그리지 않는다", () => {
    setup(GARAM, "garam-1");
    expect(screen.queryByRole("list", { name: "이전 이후" })).toBeNull();
  });
});
