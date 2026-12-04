"use client";

/**
 * LayerPanel — 표시 설정 (왼쪽 위, 접기 가능).
 * 신규 노선 등급 3종(F2 범례·F5) · 개통 목표 연도(F14) · 기존 노선 전체·노선별(F3·F4).
 * 표시 상태는 들지 않는다 — 접힘·펼침만 이 컴포넌트의 화면 상태다.
 */
import { useEffect, useId, useRef, useState, useSyncExternalStore } from "react";

import { TIER_STYLE } from "@/lib/colors";
import { existingAllState, isExistingVisible } from "@/lib/layers";
import { targetYear, tierName } from "@/lib/lines";
import type { Tier } from "@/lib/types";

import type { LayerPanelProps } from "./props";

const TIERS: readonly Tier[] = [1, 2, 3];

/** 견본 선 굵기 — 등급이 앞설수록 굵다(시안: 공사 중 5 · 계획 4). */
const SAMPLE_WIDTH: Record<Tier, number> = { 1: 5, 2: 4, 3: 3 };

/** 이 폭 이하에서는 접힌 채 시작한다 — globals.css 의 좁은 화면 기준과 같다. */
const NARROW_QUERY = "(max-width: 720px)";

function subscribeNarrow(onChange: () => void): () => void {
  if (typeof window.matchMedia !== "function") return () => {};
  const media = window.matchMedia(NARROW_QUERY);
  media.addEventListener("change", onChange);
  return () => media.removeEventListener("change", onChange);
}

function isNarrowNow(): boolean {
  return typeof window.matchMedia === "function" && window.matchMedia(NARROW_QUERY).matches;
}

/** 서버(정적 export)에서는 폭을 모른다 — 넓은 화면으로 그린다. */
function isNarrowOnServer(): boolean {
  return false;
}

const GROUP_CLASS = "m-0 min-w-0 border-0 p-0";
const LEGEND_CLASS = "mb-1 p-0 text-[11.5px] font-semibold tracking-[0.04em] text-muted";
const ROW_CLASS = "flex cursor-pointer items-center gap-2 py-0.5 text-[13px] text-ink";
const BOX_CLASS = "m-0 h-[15px] w-[15px] flex-none accent-amber";
const NOTE_CLASS = "m-0 mt-0.5 text-[11.5px] text-muted";

export default function LayerPanel({
  existingLines,
  yearRange,
  sections,
  state,
  dispatch,
  changedCount = 0,
  onOpenChanges,
}: LayerPanelProps) {
  const narrow = useSyncExternalStore(subscribeNarrow, isNarrowNow, isNarrowOnServer);
  // 사용자가 직접 접거나 펴기 전에는 화면 폭을 따른다. 처음 그림은 CSS 가 정한다 —
  // 좁은 화면에서 펼쳐졌다 접히는 깜빡임이 없도록 본문을 항상 그리고 `max-[720px]:hidden` 으로 숨긴다.
  const [userOpen, setUserOpen] = useState<boolean | null>(null);
  const open = userOpen ?? !narrow;
  const cssDecides = userOpen === null;
  const bodyId = useId();

  // 개통한 구간(7단계)은 신규 구간이 아니므로 세지 않는다
  const fresh = sections.filter((flat) => flat.tier !== "open");
  const tierCount = (tier: Tier): number => fresh.filter((flat) => flat.tier === tier).length;
  const datedYears = fresh
    .map((flat) => targetYear(flat.section.target_open))
    .filter((year): year is number => year !== null);
  const undatedCount = fresh.length - datedYears.length;
  const approxCount = fresh.filter((flat) => flat.section.geometry_kind === "approx").length;
  const noGeometryCount = fresh.filter((flat) => flat.section.geometry_kind === "none").length;

  // 상한이 없으면 슬라이더는 최대 연도에 둔다 — 개통 목표가 있는 구간이 전부 통과하는 자리다
  const sliderYear =
    yearRange === null ? null : Math.min(yearRange.max, Math.max(yearRange.min, state.yearMax ?? yearRange.max));
  const passingCount = sliderYear === null ? 0 : datedYears.filter((year) => year <= sliderYear).length;

  const names = existingLines.map((line) => line.name);
  const all = existingAllState(state, names);
  const allRef = useRef<HTMLInputElement>(null);
  useEffect(() => {
    // indeterminate 는 속성으로만 줄 수 있다
    if (allRef.current !== null) allRef.current.indeterminate = all === "some";
  }, [all, open]);

  return (
    <section
      aria-label="표시 설정"
      className="w-[236px] max-w-full rounded-lg border border-rule bg-card text-ink"
    >
      <h2 className="m-0 text-sm font-semibold">
        <button
          type="button"
          aria-expanded={open}
          aria-controls={open ? bodyId : undefined}
          onClick={() => setUserOpen(!open)}
          className="flex w-full cursor-pointer items-center justify-between rounded-lg border-0 bg-transparent px-3 py-[9px] font-[inherit] text-sm font-semibold text-ink"
        >
          <span>표시 설정</span>
          <span className="text-xs font-normal text-muted">
            {cssDecides ? (
              <>
                <span className="max-[720px]:hidden">접기</span>
                <span className="hidden max-[720px]:inline">펼치기</span>
              </>
            ) : open ? (
              "접기"
            ) : (
              "펼치기"
            )}
          </span>
        </button>
      </h2>

      {(cssDecides || open) && (
        <div
          id={bodyId}
          className={cssDecides ? "grid gap-3 px-3 pb-3 max-[720px]:hidden" : "grid gap-3 px-3 pb-3"}
        >
          {changedCount > 0 && (
            <label className={ROW_CLASS}>
              <input
                type="checkbox"
                className={BOX_CLASS}
                checked={state.changedOnly}
                onChange={(event) => dispatch({ type: "changed/set", on: event.target.checked })}
              />
              <span>이번 변경만 보기</span>
              <span className="ml-auto text-[11.5px] text-muted">{changedCount}구간</span>
            </label>
          )}
          {changedCount > 0 && onOpenChanges && (
            <button
              type="button"
              onClick={onOpenChanges}
              className="m-0 w-fit cursor-pointer justify-self-start rounded border border-amber bg-transparent px-2.5 py-0.5 text-[12.5px] font-semibold text-amber-pale hover:bg-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-amber-pale"
            >
              변경 목록 보기
            </button>
          )}

          <fieldset className={GROUP_CLASS}>
            <legend className={LEGEND_CLASS}>신규 노선</legend>
            {TIERS.map((tier) => {
              const style = TIER_STYLE[tier];
              return (
                <label key={tier} className={ROW_CLASS}>
                  <input
                    type="checkbox"
                    className={BOX_CLASS}
                    checked={state.tiers[tier]}
                    onChange={() => dispatch({ type: "tier/toggle", tier })}
                  />
                  <svg data-tier={tier} width="26" height="8" aria-hidden="true" className="flex-none">
                    <path
                      d="M1 4H25"
                      fill="none"
                      stroke={style.color}
                      strokeWidth={SAMPLE_WIDTH[tier]}
                      strokeDasharray={style.dashArray ?? undefined}
                      strokeOpacity={style.opacity}
                    />
                  </svg>
                  <span>{tierName(tier)}</span>
                  <span className="ml-auto text-[11.5px] text-muted">{tierCount(tier)}구간</span>
                </label>
              );
            })}
            {changedCount > 0 && (
              <>
                <p className={`${ROW_CLASS} cursor-default`}>
                  <span aria-hidden="true" className="h-1 w-[26px] flex-none rounded-sm bg-new" />
                  <span>수립안 · 새 구간 (고시 전)</span>
                </p>
                <p className={`${ROW_CLASS} cursor-default`}>
                  <span aria-hidden="true" className="h-1 w-[26px] flex-none rounded-sm bg-chg" />
                  <span>수립안 · 바뀐 구간</span>
                </p>
              </>
            )}
            {approxCount > 0 && (
              <p className={NOTE_CLASS}>
                개략 — 지도에 없어 역을 이어 그린 선입니다 ({approxCount}구간).
              </p>
            )}
            {noGeometryCount > 0 && (
              <p className={NOTE_CLASS}>
                선형 자료가 없는 {noGeometryCount}구간은 지도에 그리지 않고 노선 목록과 개통 일정 표에만 싣습니다.
              </p>
            )}
          </fieldset>

          <fieldset className={GROUP_CLASS}>
            <legend className={LEGEND_CLASS}>개통 목표 연도</legend>
            {yearRange !== null && sliderYear !== null ? (
              <>
                <p className="m-0 text-[13px] font-semibold text-amber-pale">{`${sliderYear}년까지 열리는 구간`}</p>
                <input
                  type="range"
                  aria-label="개통 목표 연도 상한"
                  aria-valuetext={`${sliderYear}년까지`}
                  min={yearRange.min}
                  max={yearRange.max}
                  step={1}
                  value={sliderYear}
                  onChange={(event) => {
                    const year = Number(event.target.value);
                    // 최대 연도는 "제한 없음"과 같은 결과이므로 상한을 푼다
                    dispatch({ type: "year/setMax", year: year >= yearRange.max ? null : year });
                  }}
                  className="m-0 mt-1 block w-full cursor-pointer accent-amber"
                />
                <div className="flex justify-between text-[11.5px] text-muted" aria-hidden="true">
                  <span className="year">{yearRange.min}</span>
                  <span className="year">{yearRange.max}</span>
                </div>
                <p className={NOTE_CLASS}>
                  개통 목표가 적힌 {datedYears.length}구간 가운데 {passingCount}구간
                </p>
              </>
            ) : (
              <p className={NOTE_CLASS}>개통 목표가 적힌 구간이 없습니다.</p>
            )}
            <label className={`${ROW_CLASS} mt-1`}>
              <input
                type="checkbox"
                className={BOX_CLASS}
                checked={state.includeUndated}
                onChange={(event) => dispatch({ type: "undated/set", on: event.target.checked })}
              />
              <span>개통 미정 구간 포함</span>
              <span className="ml-auto text-[11.5px] text-muted">{undatedCount}구간</span>
            </label>
          </fieldset>

          <fieldset className={GROUP_CLASS}>
            <legend className={LEGEND_CLASS}>기존 노선</legend>
            <label className={ROW_CLASS}>
              <input
                ref={allRef}
                type="checkbox"
                className={BOX_CLASS}
                checked={all === "all"}
                onChange={(event) => dispatch({ type: "existing/setAll", names, on: event.target.checked })}
              />
              <strong>전체 켜기</strong>
            </label>
            <div className="grid grid-cols-2 gap-x-1.5">
              {existingLines.map((line) => (
                <label key={line.name} className={`${ROW_CLASS} gap-1.5`}>
                  <input
                    type="checkbox"
                    className={BOX_CLASS}
                    checked={isExistingVisible(state, line.name)}
                    onChange={() => dispatch({ type: "existing/toggle", name: line.name })}
                  />
                  <span
                    data-swatch
                    aria-hidden="true"
                    className="h-1 w-3 flex-none rounded-sm"
                    style={{ backgroundColor: line.color }}
                  />
                  {/* 2열 칸(약 100px)에 다섯 글자 이름('수인분당선')이 들어가도록 조금 작게 */}
                  <span className="min-w-0 break-keep text-[12.5px]">{line.name}</span>
                </label>
              ))}
            </div>
          </fieldset>
        </div>
      )}
    </section>
  );
}
