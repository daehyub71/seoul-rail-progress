"use client";

/**
 * LinePicker — 신규 노선 고르기 (지도 아래쪽 가로 스크롤 버튼 줄).
 * 등급이 앞선 순(공사 중 → 확정 계획 → 구상), 같은 등급 안에서는 이름순으로 늘어놓는다.
 * 전 노선을 싣는다 — 필터에 걸러진 노선은 '걸러짐' 표시를 달고, 선형이 없는 노선도 고를 수 있다.
 * 노선을 고르면 그 노선의 첫 구간(개통 목표 순)을 함께 고른다 — 구간 상세가 열린다 (F7).
 */
import { useEffect, useId, useRef } from "react";
import type { KeyboardEvent } from "react";

import { CHANGE_MARK_BADGE } from "@/lib/changes";
import { isSectionVisible } from "@/lib/layers";
import { hasGeometry, sectionsOfLine, tierName, tierOf } from "@/lib/lines";
import type { ChangeMark, FlatSection, Line, Tier, TierOrOpen } from "@/lib/types";

import type { LinePickerProps } from "./props";

/** 정렬 순위 — 개통한 구간뿐인 노선은 맨 뒤. */
function tierRank(tier: TierOrOpen): number {
  return tier === "open" ? 4 : tier;
}

/** 노선의 가장 앞선 등급. 구간 하나라도 공사 중이면 공사 중 노선이다. */
function leadTier(line: Line): TierOrOpen {
  let best: TierOrOpen = "open";
  for (const section of line.sections) {
    const tier = tierOf(section.stage);
    if (tierRank(tier) < tierRank(best)) best = tier;
  }
  return best;
}

/** 노선의 변경 표식 — 구간 가운데 NEW 가 하나라도 있으면 NEW, 아니면 바뀜. 없으면 null. */
function lineChangeOf(sections: readonly FlatSection[], lineId: string): ChangeMark | null {
  let mark: ChangeMark | null = null;
  for (const flat of sections) {
    if (flat.lineId !== lineId || !flat.change) continue;
    if (flat.change === "new") return "new";
    mark = flat.change;
  }
  return mark;
}

/** 노선에 수립안(고시 전) 구간이 하나라도 있는지. 변경 표식과 별개로 본다. */
function lineHasDraft(sections: readonly FlatSection[], lineId: string): boolean {
  return sections.some((flat) => flat.lineId === lineId && flat.section.plan_status === "draft");
}

/** 버튼 안 견본 선의 끊김 — 작은 크기에 맞춘 값(실선 · 파선 · 점선, N4). */
const SAMPLE_DASH: Record<Tier, string | undefined> = { 1: undefined, 2: "5 3", 3: "1.5 3.5" };

const BUTTON_CLASS = [
  "group flex flex-none cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-full border px-[13px] py-[5px]",
  "font-[inherit] text-[13px]",
  "border-rule bg-card text-ink hover:bg-hover",
  "aria-pressed:border-amber aria-pressed:bg-amber aria-pressed:font-bold aria-pressed:text-on-amber",
  "aria-pressed:hover:bg-amber",
].join(" ");

/** 걸러진 노선의 글자는 흐리게 한다 — 고른 노선은 주황 바탕 글자를 흐리게 하지 않는다(걸러짐 표시만 단다). */
const FILTERED_TEXT = "text-muted";

export default function LinePicker({ lines, sections, state, dispatch, hideNoMapBadge = false }: LinePickerProps) {
  const baseId = useId();
  const navRef = useRef<HTMLElement>(null);

  const ordered = lines
    .map((line) => ({ line, tier: leadTier(line) }))
    .sort((a, b) => tierRank(a.tier) - tierRank(b.tier) || a.line.name.localeCompare(b.line.name, "ko"));

  // 보이는 구간이 하나라도 있는 노선 — 지도·일정 표와 같은 판정
  const visibleLineIds = new Set(
    sections.filter((flat) => isSectionVisible(state, flat)).map((flat) => flat.lineId),
  );

  // Tab 은 버튼 줄에 한 번만 멈춘다(고른 버튼, 없으면 첫 버튼). 줄 안에서는 화살표로 옮긴다
  const tabStopId = ordered.some(({ line }) => line.id === state.selectedLineId)
    ? state.selectedLineId
    : (ordered[0]?.line.id ?? null);

  useEffect(() => {
    // 고른 버튼이 보이도록 줄만 가로로 움직인다(페이지는 움직이지 않는다)
    const nav = navRef.current;
    const pressed = nav?.querySelector<HTMLElement>('button[aria-pressed="true"]');
    if (!nav || !pressed) return;
    nav.scrollLeft = pressed.offsetLeft - (nav.clientWidth - pressed.offsetWidth) / 2;
  }, [state.selectedLineId]);

  // 노선을 고르면 그 노선의 첫 구간(개통 목표 순)을 고른다 — 선형이 없어도 상세가 열린다
  function selectLine(line: Line) {
    const first = sectionsOfLine(line)[0];
    if (first === undefined) dispatch({ type: "line/select", lineId: line.id });
    else dispatch({ type: "section/select", lineId: line.id, sectionId: first.id });
  }

  function onKeyDown(event: KeyboardEvent<HTMLElement>) {
    const buttons = Array.from(navRef.current?.querySelectorAll<HTMLButtonElement>("button") ?? []);
    const at = buttons.findIndex((button) => button === document.activeElement);
    if (at === -1) return;
    let next: number;
    if (event.key === "ArrowRight") next = Math.min(at + 1, buttons.length - 1);
    else if (event.key === "ArrowLeft") next = Math.max(at - 1, 0);
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = buttons.length - 1;
    else return;
    event.preventDefault();
    buttons[next].focus();
  }

  return (
    <nav
      ref={navRef}
      aria-label="신규 노선 고르기"
      onKeyDown={onKeyDown}
      className="relative flex gap-2 overflow-x-auto p-1 [scrollbar-width:thin]"
    >
      {ordered.map(({ line, tier }) => {
        const id = `${baseId}-${line.id}`;
        const noMap = !hideNoMapBadge && !line.sections.some(hasGeometry);
        const filtered = !visibleLineIds.has(line.id);
        const pressed = state.selectedLineId === line.id;
        const change = lineChangeOf(sections, line.id);
        const draft = lineHasDraft(sections, line.id);
        const nameIds = [`${id}-name`, change === null ? null : `${id}-chg`, draft ? `${id}-draft` : null]
          .filter((part) => part !== null)
          .join(" ");
        const describedBy = [`${id}-tier`, noMap ? `${id}-nomap` : null, filtered ? `${id}-filtered` : null]
          .filter((part) => part !== null)
          .join(" ");
        return (
          <button
            key={line.id}
            type="button"
            data-line-id={line.id}
            data-tier={tier}
            data-filtered={filtered}
            aria-pressed={pressed}
            aria-labelledby={nameIds}
            aria-describedby={describedBy}
            tabIndex={line.id === tabStopId ? 0 : -1}
            onClick={() => selectLine(line)}
            className={filtered && !pressed ? `${BUTTON_CLASS} ${FILTERED_TEXT}` : BUTTON_CLASS}
          >
            {tier !== "open" && (
              <svg width="14" height="6" aria-hidden="true" className="flex-none">
                <path
                  d="M0 3H14"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={tier === 1 ? 3 : 2}
                  strokeDasharray={SAMPLE_DASH[tier]}
                />
              </svg>
            )}
            <span id={`${id}-name`}>{line.name}</span>
            {change !== null && (
              <span id={`${id}-chg`} className="chg-badge" data-kind={change}>
                {CHANGE_MARK_BADGE[change]}
              </span>
            )}
            {draft && (
              <span id={`${id}-draft`} className="chg-badge" data-kind="draft">
                수립안
              </span>
            )}
            <span id={`${id}-tier`} className="visually-hidden">
              {tierName(tier)}
            </span>
            {noMap && (
              <span
                id={`${id}-nomap`}
                className="rounded border border-current px-1 text-[10.5px] font-medium leading-[1.4] text-muted group-aria-pressed:text-on-amber"
              >
                지도 없음
              </span>
            )}
            {filtered && (
              <>
                <span
                  id={`${id}-filtered`}
                  className="visually-hidden"
                >
                  지금 표시 설정에서 가려진 노선
                </span>
                <span
                  aria-hidden="true"
                  className="rounded border border-current px-1 text-[10.5px] font-medium leading-[1.4] text-muted group-aria-pressed:text-on-amber"
                >
                  걸러짐
                </span>
              </>
            )}
          </button>
        );
      })}
    </nav>
  );
}
