"use client";

/**
 * OpeningTimeline — 개통 일정 표 (F15). 지도 아래에 전 구간을 개통 목표 순으로 늘어놓는다.
 * 선형이 없어 지도에 그리지 못하는 구간이 많으므로 이 표가 전체 목록 역할을 한다.
 * 필터에 걸러진 줄은 숨기지 않고 흐리게 한다. 공정률 숫자는 싣지 않는다(단계만).
 */
import { CHANGE_MARK_BADGE } from "@/lib/changes";
import { isSectionVisible } from "@/lib/layers";
import { formatAsOf, formatTargetOpen, sortByTargetOpen, stageName, tierName } from "@/lib/lines";
import type { FlatSection } from "@/lib/types";

import type { OpeningTimelineProps } from "./props";

/** OSM 저작권 안내 주소 — 주소를 받지 못했을 때 쓴다. */
const OSM_COPYRIGHT_URL = "https://www.openstreetmap.org/copyright";

/** 구간 범위. 시점과 종점이 같으면 이름을 하나만 적는다. */
function rangeText(flat: FlatSection): string {
  const { from, to } = flat.section;
  return from === to ? from : `${from} ~ ${to}`;
}

/** 구간 기준일 가운데 가장 늦은 것. 구간이 없으면 null. */
function latestAsOf(sections: readonly FlatSection[]): string | null {
  let latest: string | null = null;
  for (const flat of sections) {
    if (latest === null || flat.section.as_of > latest) latest = flat.section.as_of;
  }
  return latest;
}

/** 고른 구간이 보이도록 지도 영역으로 올라간다(시안과 같다). 지도 영역이 없으면 아무 일도 하지 않는다. */
function scrollToStage(): void {
  const stage = document.querySelector(".stage");
  if (stage === null || typeof stage.scrollIntoView !== "function") return;
  const reduce =
    typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  stage.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
}

const CELL = "border-b border-rule px-3 py-2 align-baseline";
const HEAD = "border-b border-rule px-3 py-2 text-left text-xs font-semibold text-muted whitespace-nowrap";

export default function OpeningTimeline({
  sections,
  state,
  dispatch,
  asOf,
  osmCopyrightUrl = OSM_COPYRIGHT_URL,
}: OpeningTimelineProps) {
  const sorted = sortByTargetOpen(sections);
  const dated = sections.filter((flat) => flat.section.target_open !== null).length;
  const fallbackAsOf = latestAsOf(sections);

  const select = (flat: FlatSection) => {
    dispatch({ type: "section/select", lineId: flat.lineId, sectionId: flat.section.id });
    scrollToStage();
  };

  return (
    <section aria-label="개통 일정" className="grid min-w-0 gap-2.5">
      <h2 className="m-0 text-lg font-bold">개통 일정</h2>
      <p className="m-0 text-muted">
        <span data-testid="timeline-summary" className="text-ink">
          개통 목표가 공식 자료에 있는 구간 <span className="year">{dated}</span> / 전체{" "}
          <span className="year">{sections.length}</span>
        </span>
        {" · "}
        <span data-testid="timeline-asof">
          {asOf !== undefined
            ? `데이터 기준일 ${formatAsOf(asOf)}`
            : fallbackAsOf !== null
              ? `구간 기준일 ${formatAsOf(fallbackAsOf)}까지`
              : "기준일 없음"}
        </span>
      </p>
      <p className="m-0 max-w-[70ch] text-[12.5px] text-muted">
        개통 목표 순이며 공식 자료에 없으면 미정으로 둡니다(추정하지 않음). 줄을 누르면 그 구간을 고릅니다. 표시
        설정에서 걸러진 구간은 흐리게 보입니다.
      </p>

      {sorted.length === 0 ? (
        <p className="m-0 rounded-lg border border-rule px-3 py-4 text-muted">실을 구간이 없습니다.</p>
      ) : (
        <div data-testid="timeline-scroll" className="overflow-x-auto rounded-lg border border-rule">
          <table className="w-full min-w-[620px] border-collapse text-[13.5px]">
            <thead>
              <tr>
                <th scope="col" className={HEAD}>개통 목표</th>
                <th scope="col" className={HEAD}>노선</th>
                <th scope="col" className={HEAD}>구간</th>
                <th scope="col" className={HEAD}>등급</th>
                <th scope="col" className={HEAD}>단계</th>
              </tr>
            </thead>
            <tbody>
              {sorted.map((flat) => {
                const dimmed = !isSectionVisible(state, flat);
                const selected = state.selectedSectionId === flat.section.id;
                return (
                  <tr
                    key={flat.section.id}
                    data-section-id={flat.section.id}
                    data-dimmed={dimmed ? "true" : "false"}
                    aria-current={selected ? "true" : undefined}
                    onClick={() => select(flat)}
                    className={`cursor-pointer [&:last-child>td]:border-b-0 hover:bg-hover ${selected ? "bg-hover" : ""} ${
                      dimmed ? "opacity-45" : ""
                    }`}
                  >
                    <td className={`${CELL} year ${flat.section.target_open === null ? "text-muted" : ""}`}>
                      {formatTargetOpen(flat.section.target_open)}
                    </td>
                    <td className={`${CELL} whitespace-nowrap`}>{flat.lineName}</td>
                    <td className={CELL}>
                      {/* 줄의 클릭 처리 하나로 모은다 — 버튼의 클릭·Enter 가 줄로 올라간다 */}
                      <button
                        type="button"
                        className="cursor-pointer border-0 bg-transparent p-0 text-left font-[inherit] text-ink max-[720px]:min-h-7"
                      >
                        {rangeText(flat)}
                      </button>
                      {flat.change && (
                        <span className="chg-badge ml-1.5 whitespace-nowrap" data-kind={flat.change}>
                          {CHANGE_MARK_BADGE[flat.change]}
                        </span>
                      )}
                      {flat.section.plan_status === "draft" && (
                        <span className="chg-badge ml-1.5 whitespace-nowrap" data-kind="draft">
                          수립안
                        </span>
                      )}
                    </td>
                    <td className={`${CELL} whitespace-nowrap`}>
                      <span className="tier-tag" data-tier={flat.tier === "open" ? undefined : flat.tier}>
                        {tierName(flat.tier)}
                      </span>
                      {dimmed && <span className="visually-hidden">표시 설정에서 걸러짐</span>}
                    </td>
                    <td className={`${CELL} whitespace-nowrap`}>{stageName(flat.section.stage)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <p data-testid="timeline-osm" className="m-0 text-[12px] text-muted">
        노선 선형: © <a href={osmCopyrightUrl}>OpenStreetMap</a> 기여자, ODbL
      </p>
    </section>
  );
}
