/**
 * 컴포넌트 props 계약 — 세 레인이 함께 기대는 타입이다.
 * 공유 파일이므로 레인 혼자 고치지 않는다 (docs/WEB_CONTRACT.md §4·§6).
 *
 * 모든 컴포넌트는 같은 `state`(표시 상태)와 `dispatch` 를 받는다. 상태를 따로 들지 않는다 —
 * 접힘·펼침처럼 그 컴포넌트 안에서만 쓰는 화면 상태만 예외다.
 */
import type { Dispatch } from "react";

import type { LayerAction, LayerState } from "@/lib/layers";
import type {
  ChangeItem,
  ChangeSet,
  ExistingFeatureCollection,
  FlatSection,
  Line,
  NewsItem,
  SectionFeatureCollection,
  StationsDoc,
} from "@/lib/types";

export type LayerDispatch = Dispatch<LayerAction>;

/** 기존 노선 하나 — 체크박스 한 줄. existing.geojson 의 kind=line 순서 그대로. */
export interface ExistingLineInfo {
  name: string;
  color: string;
}

/** 지도 (F1·F2·F6·F8·F13) — 레인 A */
export interface RailMapProps {
  /** 전 구간(걸러지지 않은 것). 보이는지는 `isSectionVisible(state, flat)` 로 정한다. */
  sections: FlatSection[];
  /** 구간 선형. `sectionIdsOfFeature` 로 구간과 잇는다. 좌표는 [경도, 위도]. */
  sectionFeatures: SectionFeatureCollection;
  /** 기존 노선(kind=line)과 강(kind=river). */
  existing: ExistingFeatureCollection;
  stations: StationsDoc;
  state: LayerState;
  dispatch: LayerDispatch;
}

/** 표시 설정 (F2 범례·F3·F4·F5·F14) — 레인 B */
export interface LayerPanelProps {
  existingLines: ExistingLineInfo[];
  /** 개통 목표 연도의 범위 — 연도 슬라이더. 개통 목표가 하나도 없으면 null. */
  yearRange: { min: number; max: number } | null;
  /** 전 구간 — 등급별 개수 등을 보일 때 쓴다. */
  sections: FlatSection[];
  state: LayerState;
  dispatch: LayerDispatch;
  /** 변경 표식이 있는 구간 수 — 0 보다 크면 「이번 변경만 보기」를 보인다 (F19). 없으면 0 으로 본다. */
  changedCount?: number;
  /** 변경 목록을 연다 — 띠를 닫은 뒤에도 목록을 열 수 있게 표시 설정에 단추를 둔다. changedCount 가 0 보다 클 때만 보인다. */
  onOpenChanges?: () => void;
}

/** 노선 고르기 — 지도 아래쪽 버튼 줄 — 레인 B */
export interface LinePickerProps {
  /** 신규 노선 전부, lines.json 순서. */
  lines: Line[];
  /** 전 구간 — 노선에 보이는 구간이 있는지 가릴 때 쓴다. */
  sections: FlatSection[];
  state: LayerState;
  dispatch: LayerDispatch;
  /** 지도 대신 도식을 보는 중이면 true — 모든 노선이 도식에 있으므로 '지도 없음' 표시를 달지 않는다. */
  hideNoMapBadge?: boolean;
}

/** 구간 상세 (F7·F8·F11·F12·F16, F6 의 노선 켜기) — 레인 C */
export interface SectionDetailProps {
  /** 고른 노선. 없으면 null. */
  line: Line | null;
  /** 고른 구간 id. null 이면 아무것도 그리지 않는다. */
  sectionId: string | null;
  state: LayerState;
  dispatch: LayerDispatch;
  /** 고른 노선의 최근 소식(새것이 앞). 없으면 빈 배열 — 목록을 그리지 않는다. */
  news: NewsItem[];
  /** 고른 구간의 변경 내역 — 「이전 → 이후」 (F20). 없으면 빈 배열로 본다. */
  changes?: { set: ChangeSet; item: ChangeItem }[];
}

/** 개통 일정 표 (F15) — 레인 C */
export interface OpeningTimelineProps {
  /** 전 구간, lines.json 순서(정렬 전). `sortByTargetOpen` 으로 늘어놓는다. */
  sections: FlatSection[];
  /** 데이터 기준일(meta.as_of). 없으면 구간 기준일 가운데 가장 늦은 것을 적는다. */
  asOf?: string;
  /** OSM 저작권 안내 주소(meta.osm.copyright_url). 없으면 OSM 공식 주소를 쓴다. */
  osmCopyrightUrl?: string;
  state: LayerState;
  dispatch: LayerDispatch;
}

/** 변경 소식 띠 (F17) — 지도 위 한 줄. 닫으면 이 화면에서만 숨는다(컴포넌트 안의 상태). */
export interface ChangeBannerProps {
  set: ChangeSet;
  /** 「변경 보기」를 누르면 변경 목록을 연다. */
  onOpen: () => void;
}

/** 변경 목록 (F18) — 구간 상세 자리에 뜬다. 구간이 있는 항목을 누르면 `section/select` 를 보낸다. */
export interface ChangeListProps {
  set: ChangeSet;
  state: LayerState;
  dispatch: LayerDispatch;
  onClose: () => void;
}
