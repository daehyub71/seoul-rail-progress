"use client";

/**
 * SectionDetail — 구간 상세 (F7·F8·F11·F12, F6 의 노선 켜기).
 * 데스크톱은 오른쪽 패널, 720px 이하는 아래에서 올라오는 판이다 — 자리는 `.slot-detail` 이 정하고
 * 여기서는 내용과 겉모양만 그린다. 공정률 숫자는 싣지 않는다(단계만).
 */
import { useEffect } from "react";

import { CHANGE_GROUP_BADGE, groupOf } from "@/lib/changes";
import { existingLineColor, existingLineNameOf } from "@/lib/colors";
import { isExistingVisible } from "@/lib/layers";
import {
  STAGES,
  formatAsOf,
  formatTargetOpen,
  sectionsOfLine,
  stageName,
  tierName,
  tierOf,
  undecidedNote,
} from "@/lib/lines";
import type { GeometryKind, NearbyStation, Section, Stage, TierOrOpen } from "@/lib/types";

import type { SectionDetailProps } from "./props";

/** 선형 상태 안내 — 구간 선형이 그대로 있으면(osm) 안내가 없다. */
const GEOMETRY_NOTES: Readonly<Record<GeometryKind, string | null>> = {
  osm: null,
  "osm-partial": "선형 일부만 있습니다. 지도의 선은 이 구간의 일부입니다.",
  point: "역 하나짜리 구간이라 선 대신 역 표식으로만 그립니다.",
  "osm-line": "이 노선은 구간별로 나눠 그리지 못했습니다. 지도의 선은 노선 전체입니다.",
  approx: "개략 선형입니다. 경유 역을 이어 그린 선이라 실제 선형과 다를 수 있습니다.",
  none: "지도에 그릴 선형이 아직 없습니다.",
};

/** 최근 소식은 최대 이만큼만 보인다. */
const NEWS_LIMIT = 5;
/** 진행률 숫자가 든 제목은 그리지 않는다 — 공정률은 싣지 않는다는 원칙의 두 번째 방어선. */
const PERCENT_TEXT = /\d+(\.\d+)?\s*%/;

const SUBHEAD = "m-0 mb-1.5 text-[11.5px] font-semibold tracking-wide text-muted";

/** 구간 범위. 시점과 종점이 같으면(역 하나짜리 구간) 이름을 하나만 적는다. */
function rangeText(section: Section): string {
  return section.from === section.to ? section.from : `${section.from} ~ ${section.to}`;
}

/** 출처 주소의 도메인("www." 제외). 주소를 읽지 못하면 빈 문자열. */
function domainOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
}

/** 영상 게시일 — 날짜 꼴이면 한국어로, 아니면 받은 그대로. */
function publishedText(published: string): string {
  return /^\d{4}-\d{2}-\d{2}/.test(published) ? formatAsOf(published.slice(0, 10)) : published;
}

/** 등급 배지 — 지도의 선 모양과 같은 테두리(실선·파선·점선). 개통(7단계)은 등급이 없다. */
function TierBadge({ tier, testId }: { tier: TierOrOpen; testId?: string }) {
  return (
    <span className="tier-tag" data-tier={tier === "open" ? undefined : tier} data-testid={testId}>
      {tierName(tier)}
    </span>
  );
}

/** 7단계 진행 표시 (F12) — 지난 단계 · 지금 단계(강조) · 남은 단계. */
function StageSteps({ current }: { current: Stage }) {
  return (
    <ol aria-label="7단계 진행" className="m-0 grid list-none gap-0.5 p-0">
      {STAGES.map((stage) => {
        const stepState = stage < current ? "done" : stage === current ? "current" : "todo";
        const rowClass =
          stepState === "current"
            ? "bg-amber font-bold text-on-amber"
            : stepState === "done"
              ? "text-ink"
              : "text-muted";
        const dotClass =
          stepState === "current"
            ? "border-on-amber"
            : stepState === "done"
              ? "border-amber bg-amber text-on-amber"
              : "border-rule";
        return (
          <li
            key={stage}
            data-state={stepState}
            aria-current={stepState === "current" ? "step" : undefined}
            className={`flex items-center gap-2 rounded px-1.5 py-0.5 text-[13px] ${rowClass}`}
          >
            <span
              aria-hidden="true"
              className={`grid h-[18px] w-[18px] flex-none place-items-center rounded-full border font-mono text-[11px] font-semibold ${dotClass}`}
            >
              {stage}
            </span>
            <span>{stageName(stage)}</span>
            <span className={stepState === "current" ? "ml-auto text-[11.5px]" : "visually-hidden"}>
              {stepState === "done" ? "지남" : stepState === "current" ? "지금 단계" : "남음"}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

/** 가까운 역 하나의 노선들 — 기존 노선 이름으로 바꾼 것(겹치면 한 번)과 바꾸지 못한 표기. */
function splitLines(station: NearbyStation): { known: string[]; unknown: string[] } {
  const known: string[] = [];
  const unknown: string[] = [];
  for (const csvName of station.lines) {
    const name = existingLineNameOf(csvName);
    const bucket = name === null ? unknown : known;
    const value = name ?? csvName;
    if (!bucket.includes(value)) bucket.push(value);
  }
  return { known, unknown };
}

export default function SectionDetail({ line, sectionId, state, dispatch, news, changes = [] }: SectionDetailProps) {
  const section = line?.sections.find((candidate) => candidate.id === sectionId);
  const open = line !== null && section !== undefined;

  // Escape 는 초점이 어디에 있든(지도 · 노선 버튼 줄) 상세를 닫는다 — 문서에서 듣는다
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") dispatch({ type: "section/clear" });
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [open, dispatch]);

  if (line === null || section === undefined) return null;

  const tier = tierOf(section.stage);
  const geometryNote = GEOMETRY_NOTES[section.geometry_kind];
  const siblings = sectionsOfLine(line);
  const close = () => dispatch({ type: "section/clear" });
  const newsShown = news.filter((item) => !PERCENT_TEXT.test(item.title)).slice(0, NEWS_LIMIT);
  const isDraft = section.plan_status === "draft";

  return (
    <aside
      aria-label="구간 상세"
      className="rounded-lg border border-rule bg-card text-ink max-[720px]:rounded-b-none max-[720px]:border-x-0 max-[720px]:border-b-0"
    >
      <header className="sticky top-0 z-10 flex items-start justify-between gap-3 rounded-t-lg border-b border-rule bg-raised px-3.5 py-2.5">
        <div className="min-w-0">
          <h2 className="m-0 text-[15px] font-bold leading-snug">{line.name}</h2>
          <p className="m-0 text-[13px]" data-testid="section-range">
            {rangeText(section)}
          </p>
        </div>
        <button
          type="button"
          onClick={close}
          className="flex-none cursor-pointer rounded border border-rule bg-transparent px-2.5 py-1 text-[12.5px] text-ink hover:bg-hover"
        >
          닫기
        </button>
      </header>

      <div className="grid gap-3.5 px-3.5 pb-[calc(14px+env(safe-area-inset-bottom,0px))] pt-3">
        {isDraft && (
          <div className="grid gap-1">
            <p className="m-0">
              <span className="chg-badge" data-kind="draft">
                5차 수립안 · 고시 전
              </span>
            </p>
            <p className="m-0 text-[12.5px] text-muted">
              공청회에서 공개된 수립안입니다. 확정 · 고시 전이라 구간과 경유지가 바뀔 수 있습니다.
            </p>
          </div>
        )}

        <div className="grid gap-1">
          <p className="m-0 text-[13px] leading-relaxed">
            <TierBadge tier={tier} testId="tier-badge" /> · {stageName(section.stage)} · 개통 목표{" "}
            <span className="year">{formatTargetOpen(section.target_open)}</span>
          </p>
          <p className="m-0 text-[12.5px] text-muted">
            종류 <span data-testid="section-kind">{section.kind}</span> · 기준일 {formatAsOf(section.as_of)}
          </p>
        </div>

        {geometryNote !== null && (
          <p
            data-testid="geometry-note"
            className="m-0 border-l-[3px] border-amber bg-raised px-2.5 py-1.5 text-[12.5px]"
          >
            {geometryNote}
          </p>
        )}

        {changes.length > 0 && (
          <div>
            <h3 className={SUBHEAD}>이전 → 이후</h3>
            <ul aria-label="이전 이후" className="m-0 grid list-none gap-2 p-0">
              {changes.map(({ set, item }, index) => {
                const group = groupOf(item.kind);
                return (
                  <li
                    key={`${set.id}-${index}`}
                    className="grid gap-1 rounded border border-rule bg-raised px-2.5 py-2 text-[13px]"
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="chg-badge" data-kind={group}>
                        {CHANGE_GROUP_BADGE[group]}
                      </span>
                      <span className="text-[11.5px] text-muted">
                        {set.title} · {set.date}
                      </span>
                    </div>
                    <p className="m-0 grid grid-cols-[auto_1fr] gap-x-2 gap-y-0.5 text-[13px]">
                      {item.before !== null && (
                        <>
                          <span className="text-muted">이전</span>
                          <span>{item.before}</span>
                        </>
                      )}
                      {item.after !== null && (
                        <>
                          <span className="text-muted">이후</span>
                          <span>{item.after}</span>
                        </>
                      )}
                    </p>
                    {item.note !== null && <p className="m-0 text-[12px] text-muted">{item.note}</p>}
                  </li>
                );
              })}
            </ul>
          </div>
        )}

        <div>
          <h3 className={SUBHEAD}>진행 단계</h3>
          <StageSteps current={section.stage} />
        </div>

        <div>
          <h3 className={SUBHEAD}>출처</h3>
          <ul aria-label="출처" className="m-0 grid list-none gap-1 p-0 text-[13px]">
            {section.sources.map((source) => (
              <li key={source.url}>
                <a href={source.url} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">
                  {source.title}
                  <span className="visually-hidden"> (새 탭)</span>
                </a>{" "}
                <span className="break-all text-[11.5px] text-muted">{domainOf(source.url)}</span>
              </li>
            ))}
          </ul>
        </div>

        <div>
          <h3 className={SUBHEAD}>
            이 노선의 구간 <span className="font-mono">{siblings.length}</span>개 · 개통 목표 순
          </h3>
          <ul aria-label={`${line.name}의 구간`} className="m-0 grid list-none gap-1 p-0">
            {siblings.map((sibling) => {
              const isCurrent = sibling.id === section.id;
              return (
                <li key={sibling.id}>
                  <button
                    type="button"
                    aria-current={isCurrent ? "true" : undefined}
                    onClick={() => dispatch({ type: "section/select", lineId: line.id, sectionId: sibling.id })}
                    className={`grid w-full cursor-pointer grid-cols-[auto_1fr_auto] items-baseline gap-2 rounded border px-2 py-1 text-left text-[13px] text-ink hover:bg-hover ${
                      isCurrent ? "border-amber bg-hover" : "border-rule bg-transparent"
                    }`}
                  >
                    <span className="year text-[12.5px]">{formatTargetOpen(sibling.target_open)}</span>
                    <span className="min-w-0">{rangeText(sibling)}</span>
                    <TierBadge tier={tierOf(sibling.stage)} />
                  </button>
                </li>
              );
            })}
          </ul>
        </div>

        {section.nearby_stations.length > 0 && (
          <div>
            <h3 className={SUBHEAD}>선형 가까이에 있는 기존 역</h3>
            <ul aria-label="선형 가까이에 있는 기존 역" className="m-0 grid list-none gap-1.5 p-0 text-[13px]">
              {section.nearby_stations.map((station) => {
                const { known, unknown } = splitLines(station);
                return (
                  <li key={station.station} className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    {station.position === "undecided" ? (
                      <>
                        <span className="font-semibold">{station.plan_name ?? station.station}</span>
                        <span className="chg-badge" data-kind="draft">
                          위치 미정
                        </span>
                        <span className="text-[12px] text-muted">임시로 {station.station}역 자리</span>
                      </>
                    ) : (
                      <span className="font-semibold">{station.station}</span>
                    )}
                    {known.map((name) => {
                      const on = isExistingVisible(state, name);
                      return (
                        <button
                          key={name}
                          type="button"
                          aria-pressed={on}
                          title={on ? `${name} — 지도에 켜져 있음` : `${name} — 눌러서 지도에 켜기`}
                          onClick={() => dispatch({ type: "existing/set", name, on: true })}
                          className={`inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-rule px-2 py-px text-[12px] hover:bg-hover max-[720px]:min-h-7 ${
                            on ? "bg-raised text-ink" : "bg-transparent text-muted"
                          }`}
                        >
                          <span
                            aria-hidden="true"
                            className="h-1 w-3 flex-none rounded-sm"
                            style={{ background: existingLineColor(name) }}
                          />
                          {name}
                          <span className="text-[11px] text-muted">{on ? "켜짐" : "켜기"}</span>
                        </button>
                      );
                    })}
                    {unknown.map((name) => (
                      <span key={name} className="text-[12px] text-muted">
                        {name}
                      </span>
                    ))}
                  </li>
                );
              })}
            </ul>
            {section.nearby_stations
              .filter((station) => station.position === "undecided")
              .map((station) => (
                <p
                  key={`undecided-${station.station}`}
                  className="m-0 mt-1.5 border-l-2 border-dashed border-[var(--new)] pl-2 text-[12px] leading-relaxed"
                >
                  {undecidedNote(station)}
                </p>
              ))}
            <p className="m-0 mt-1.5 text-[11.5px] text-muted">
              선형에서 가까운 운영 역입니다. 환승역으로 확정된 것은 아닙니다. 노선 이름을 누르면 지도에 그 노선을
              켭니다.
            </p>
          </div>
        )}

        {newsShown.length > 0 && (
          <div>
            <h3 className={SUBHEAD}>최근 소식</h3>
            <ul aria-label="최근 소식" className="m-0 grid list-none gap-1.5 p-0 text-[13px]">
              {newsShown.map((item) => (
                <li key={`${item.url}|${item.published}`}>
                  <a href={item.url} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">
                    {item.title}
                    <span className="visually-hidden"> (새 탭)</span>
                  </a>
                  <span className="block text-[11.5px] text-muted">
                    {[item.publisher, formatAsOf(item.published)].filter((part) => part !== "").join(" · ")}
                  </span>
                </li>
              ))}
            </ul>
            <p className="m-0 mt-1.5 text-[11.5px] text-muted">
              자동으로 모은 참고 링크입니다. 단계·개통 목표의 근거가 아닙니다.
            </p>
          </div>
        )}

        {line.videos.length > 0 && (
          <div>
            <h3 className={SUBHEAD}>관련 영상</h3>
            <ul aria-label="관련 영상" className="m-0 grid list-none gap-1.5 p-0 text-[13px]">
              {line.videos.map((video) => (
                <li key={video.url}>
                  <a href={video.url} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">
                    {video.title}
                    <span className="visually-hidden"> (새 탭)</span>
                  </a>
                  <span className="block text-[11.5px] text-muted">
                    {video.channel} · {publishedText(video.published)}
                  </span>
                </li>
              ))}
            </ul>
            <p className="m-0 mt-1.5 text-[11.5px] text-muted">영상은 등급·단계의 근거가 아닙니다.</p>
          </div>
        )}
      </div>
    </aside>
  );
}
