"use client";

/**
 * RailApp — 화면 껍데기. 표시 상태(useReducer 하나)를 들고 다섯 컴포넌트에 내려준다.
 * 배치는 DESIGN §2 IA 와 합의된 시안을 따른다. 공유 파일이다 — 레인 혼자 고치지 않는다.
 */
import dynamic from "next/dynamic";
import { useMemo, useReducer, useState } from "react";

import ChangeBanner from "@/components/ChangeBanner";
import ChangeList from "@/components/ChangeList";
import LayerPanel from "@/components/LayerPanel";
import LinePicker from "@/components/LinePicker";
import OpeningTimeline from "@/components/OpeningTimeline";
import SchematicView from "@/components/SchematicView";
import SectionDetail from "@/components/SectionDetail";
import { activeChangeSet, changeMarks, changesOfSection } from "@/lib/changes";
import { existingLineColor } from "@/lib/colors";
import { createLayerState, layersReducer } from "@/lib/layers";
import { defaultLineId, flattenSections, formatAsOf, yearRange } from "@/lib/lines";
import type { AppData } from "@/lib/types";

import type { ExistingLineInfo } from "./props";

// Leaflet 은 window 가 있어야 하므로 서버에서 그리지 않는다.
const RailMap = dynamic(() => import("@/components/RailMap"), {
  ssr: false,
  loading: () => <p className="stage-loading">지도 데이터를 불러오는 중…</p>,
});

/** 처음에 골라 둘 노선 — 시안과 같다. 데이터에 없으면 공사 중 첫 노선을 고른다. */
const DEFAULT_LINE_ID = "sinansan";

/** 화면 보기 방식 — 실제 지도(기본) 또는 도식 노선도 (F10). */
type ViewMode = "map" | "diagram";

export interface RailAppProps {
  data: AppData;
}

export default function RailApp({ data }: RailAppProps) {
  const lines = data.lines.lines;
  const [state, dispatch] = useReducer(layersReducer, lines, (all) =>
    createLayerState({ selectedLineId: defaultLineId(all, DEFAULT_LINE_ID) }),
  );

  // 변경 소식 (F17~F19) — 기준일에서 60일 안의 가장 새 묶음만 띄우고, 그 묶음의 표식을 구간에 붙인다
  const active = useMemo(() => activeChangeSet(data.changes, data.buildDate), [data.changes, data.buildDate]);
  const marks = useMemo(() => changeMarks(active), [active]);
  const sections = useMemo(() => flattenSections(lines, marks), [lines, marks]);
  const range = useMemo(() => yearRange(sections), [sections]);
  const existingLines = useMemo<ExistingLineInfo[]>(
    () =>
      data.existing.features
        .filter((feature) => feature.properties.kind === "line")
        .map((feature) => ({ name: feature.properties.name, color: existingLineColor(feature.properties.name) })),
    [data.existing],
  );
  const selectedLine = lines.find((line) => line.id === state.selectedLineId) ?? null;
  const [viewMode, setViewMode] = useState<ViewMode>("map");
  // 변경 목록을 구간 상세 자리에 띄울지 (F18) — 구간을 고르면 상세가 앞서고, 상세를 닫으면 목록으로 돌아온다
  const [changesOpen, setChangesOpen] = useState(false);

  // 변경 목록은 구간 상세 자리에 뜨므로, 고른 구간을 비우고 연다 (띠·표시 설정 공통)
  const openChanges = () => {
    dispatch({ type: "section/clear" });
    setChangesOpen(true);
  };

  const attribution = (
    <>
      노선: © <a href={data.meta.osm.copyright_url}>OpenStreetMap</a> 기여자 · 데이터 기준일{" "}
      {formatAsOf(data.meta.as_of)} · 함께 보기:{" "}
      <a href="https://seoul-redev-progress.50vibelog.workers.dev" target="_blank" rel="noopener noreferrer">
        서울 정비사업 지도
      </a>{" "}
      ·{" "}
      <a href="https://sudogwon-onbid-web.50vibelog.workers.dev" target="_blank" rel="noopener noreferrer">
        공매 물건 지도
      </a>
    </>
  );

  return (
    <main>
      <div className="stage">
        {active !== null && (
          <div className="over slot-banner">
            <ChangeBanner set={active} onOpen={openChanges} />
          </div>
        )}
        {viewMode === "map" ? (
          <RailMap
            sections={sections}
            sectionFeatures={data.sectionFeatures}
            existing={data.existing}
            stations={data.stations}
            state={state}
            dispatch={dispatch}
          />
        ) : (
          <SchematicView schematic={data.schematic} sections={sections} state={state} dispatch={dispatch} />
        )}
        <header className="over slot-title">
          <h1>수도권 철도 공사 현황</h1>
          {selectedLine !== null && <span className="now">· {selectedLine.name}</span>}
          {/* 제목 칸은 클릭을 막으므로 단추 묶음만 다시 받는다 */}
          <div className="view-switch" role="group" aria-label="보기 방식">
            <button type="button" aria-pressed={viewMode === "map"} onClick={() => setViewMode("map")}>
              실제 지도
            </button>
            <button type="button" aria-pressed={viewMode === "diagram"} onClick={() => setViewMode("diagram")}>
              도식 노선도
            </button>
          </div>
        </header>
        <p className="over slot-attr m-0">{attribution}</p>
        <div className="over slot-panel">
          <LayerPanel
            existingLines={existingLines}
            yearRange={range}
            sections={sections}
            state={state}
            dispatch={dispatch}
            changedCount={marks.size}
            onOpenChanges={openChanges}
          />
        </div>
        <div className="over slot-detail">
          {changesOpen && active !== null && state.selectedSectionId === null ? (
            <ChangeList set={active} state={state} dispatch={dispatch} onClose={() => setChangesOpen(false)} />
          ) : (
            <SectionDetail
              line={selectedLine}
              sectionId={state.selectedSectionId}
              state={state}
              dispatch={dispatch}
              news={selectedLine === null ? [] : (data.news.lines[selectedLine.id] ?? [])}
              changes={state.selectedSectionId ? changesOfSection(data.changes, state.selectedSectionId) : []}
            />
          )}
        </div>
        <div className="over slot-picker">
          <LinePicker
            lines={lines}
            sections={sections}
            state={state}
            dispatch={dispatch}
            hideNoMapBadge={viewMode === "diagram"}
          />
        </div>
      </div>
      <div className="below">
        {/* 좁은 화면에서는 지도 위 출처 표기가 숨으므로 여기서 대신 보인다 */}
        <p className="below-attr">{attribution}</p>
        <OpeningTimeline
          sections={sections}
          asOf={data.meta.as_of}
          osmCopyrightUrl={data.meta.osm.copyright_url}
          state={state}
          dispatch={dispatch}
        />
      </div>
    </main>
  );
}
