/**
 * 지도 보조 로직 — Leaflet 없이 계산만 하는 순수 함수 (레인 A).
 *
 * 무엇을 그릴지(보임 판정), 어떤 선 모양으로 그릴지, 설명 상자·역 이름표를 어디에 둘지를 정한다.
 * 색·굵기 값은 `@/lib/colors`, 보임 판정은 `@/lib/layers` 의 계약을 그대로 쓴다.
 */
import {
  CHANGE_COLORS,
  CHANGE_HALO,
  COLORS,
  existingLineColor,
  existingLineNameOf,
  LINE_STYLE,
  OTHER_RAIL_NAME,
  TIER_STYLE,
} from "@/lib/colors";
import { isSectionVisible, type LayerState } from "@/lib/layers";
import { formatTargetOpen, hasGeometry, sectionIdsOfFeature, tierName, undecidedLabel } from "@/lib/lines";
import type {
  ChangeMark,
  ExistingStation,
  FlatSection, LonLat, SectionFeature, SectionFeatureCollection,
  Tier,
} from "@/lib/types";

/** Leaflet 좌표 — [위도, 경도]. */
export type LatLng = [number, number];

/** 화면 좌표(지도 영역 왼쪽 위가 원점, 픽셀). */
export interface ScreenPoint {
  x: number;
  y: number;
}

/** 화면 위의 네모 자리. */
export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** 지도에 그릴 신규 선형 하나 (sections.geojson 의 feature 하나). */
export interface Drawable {
  /** 구간 id. 공유 선형은 노선 id. */
  key: string;
  lineId: string;
  lineName: string;
  /** 공유 선형(osm-line)은 구간을 가릴 수 없으므로 null. */
  sectionId: string | null;
  shared: boolean;
  /** 이 선형이 그리는 구간 가운데 지금 보이는 것. 하나 이상이다. */
  flats: FlatSection[];
  /** 이 선형을 같이 쓰는 구간 수(걸러진 것 포함). */
  totalSections: number;
  /** 선 모양을 정하는 등급 — 보이는 구간 가운데 가장 앞선 등급. */
  tier: Tier;
  selected: boolean;
  /** 선형이 구간의 일부만 있다(osm-partial) — 설명 상자에 밝힌다. */
  partial: boolean;
  /** 개략 선형(approx) — 설명 상자에 「개략」을 밝힌다. */
  approx?: boolean;
  /** 이 선형이 그리는 구간의 변경 표식 가운데 가장 강한 것. 없으면 null 또는 키 없음. */
  change?: ChangeMark | null;
  /** 이 선형이 그리는 구간 가운데 수립안(plan_status draft)이 있으면 true — 변경 띠가 내려가도 설명 상자에 남긴다. */
  draft: boolean;
  positions: LatLng[][];
}

/** 역 하나짜리 구간의 역 표식(point). 누르면 그 구간을 고른다. */
export interface StationMark {
  key: string;
  lineId: string;
  sectionId: string;
  /** 표식 이름표 — 구간의 시점(역 하나짜리 구간은 시점과 종점이 같다). */
  name: string;
  tier: Tier;
  selected: boolean;
  /** 수립안(고시 전) 구간이면 true — 표식 이름에 밝힌다. */
  draft: boolean;
  /** Leaflet 좌표 [위도, 경도]. */
  at: LatLng;
}

/** 이 확대 단계보다 낮으면 역 이름표·연도 표식을 숨긴다. */
export const LABEL_MIN_ZOOM = 10;
/** 이 폭(px)부터 넓은 화면으로 본다 — 시안과 같다. */
export const WIDE_MIN_WIDTH = 720;
/**
 * nearby_stations 의 역 이름을 운영 역 좌표와 이을 때 허용하는 선형까지의 거리(m).
 * 파이프라인 기준은 150 m 지만 화면 선형은 단순화돼 있어 여유를 둔다. 이보다 멀면 다른 역으로 보고 싣지 않는다.
 */
export const STATION_MATCH_MAX_M = 500;

const M_PER_DEG = 111_320;

/** GeoJSON MultiLineString 좌표([경도, 위도])를 Leaflet 순서([위도, 경도])로 뒤집는다. */
export function toLatLngs(coordinates: readonly (readonly LonLat[])[]): LatLng[][] {
  return coordinates.map((part) => part.map(([lon, lat]): LatLng => [lat, lon]));
}

/** feature 의 좌표를 Leaflet 순서로. 점은 한 점짜리 선으로 본다 — 범위 계산에 함께 쓴다. */
export function featureLatLngs(feature: SectionFeature): LatLng[][] {
  if (feature.geometry.type === "Point") {
    const [lon, lat] = feature.geometry.coordinates;
    return [[[lat, lon]]];
  }
  return toLatLngs(feature.geometry.coordinates);
}

/**
 * 지도에 그릴 신규 선형 목록. 선형이 있고 보이는 구간만 남긴다.
 * 고른 노선이 배열 뒤쪽에 온다 — 뒤에 그린 것이 위에 놓인다.
 */
export function buildDrawables(
  sections: readonly FlatSection[],
  features: SectionFeatureCollection,
  state: LayerState,
): Drawable[] {
  const byId = new Map(sections.map((flat) => [flat.section.id, flat]));
  const list: Drawable[] = [];
  for (const feature of features.features) {
    // 점 표식(역 하나짜리 구간)은 buildStationMarks 가 맡는다
    if (feature.geometry.type !== "MultiLineString") continue;
    const props = feature.properties;
    const ids = sectionIdsOfFeature(props);
    const flats = ids
      .map((id) => byId.get(id))
      .filter(
        (flat): flat is FlatSection =>
          flat !== undefined && hasGeometry(flat.section) && isSectionVisible(state, flat),
      );
    const tiers = flats.map((flat) => flat.tier).filter((tier): tier is Tier => tier !== "open");
    if (flats.length === 0 || tiers.length === 0) continue;
    list.push({
      key: props.section_id ?? props.line_id,
      lineId: props.line_id,
      lineName: flats[0].lineName,
      sectionId: props.section_id,
      shared: props.section_id === null,
      flats,
      totalSections: ids.length,
      tier: Math.min(...tiers) as Tier,
      selected: props.line_id === state.selectedLineId,
      partial: props.geometry_kind === "osm-partial",
      approx: props.geometry_kind === "approx",
      change: strongestChange(flats),
      draft: flats.some((flat) => flat.section.plan_status === "draft"),
      positions: toLatLngs(feature.geometry.coordinates),
    });
  }
  return [...list.filter((d) => !d.selected), ...list.filter((d) => d.selected)];
}

/** 구간들의 변경 표식 가운데 가장 강한 것 — NEW 가 바뀜보다 앞선다. */
function strongestChange(flats: readonly FlatSection[]): ChangeMark | null {
  if (flats.some((flat) => flat.change === "new")) return "new";
  if (flats.some((flat) => flat.change === "changed")) return "changed";
  return null;
}

/**
 * 변경 표식의 번짐 선 — 등급 선 밑에 까는 굵고 옅은 선. 표식이 없으면 null.
 * 고른 구간이면 더 진하게 한다. 선 모양(실선·파선·점선)은 등급 선이 그대로 정한다.
 */
export function haloStyleOf(change: ChangeMark | null | undefined, pickedSection: boolean): PathStyle | null {
  if (!change) return null;
  return {
    color: CHANGE_COLORS[change].halo,
    weight: CHANGE_HALO.weight,
    opacity: pickedSection ? CHANGE_HALO.selectedOpacity : CHANGE_HALO.opacity,
  };
}

/**
 * 역 하나짜리 구간의 역 표식. 구간이 보이는 것(등급·연도 필터)만 싣는다.
 * 개통한 구간(7단계)은 신규가 아니므로 싣지 않는다.
 */
export function buildStationMarks(
  sections: readonly FlatSection[],
  features: SectionFeatureCollection,
  state: LayerState,
): StationMark[] {
  const byId = new Map(sections.map((flat) => [flat.section.id, flat]));
  const marks: StationMark[] = [];
  for (const feature of features.features) {
    if (feature.geometry.type !== "Point" || feature.properties.geometry_kind !== "point") continue;
    const sectionId = feature.properties.section_id;
    const flat = byId.get(sectionId);
    if (flat === undefined || flat.tier === "open" || !isSectionVisible(state, flat)) continue;
    const [lon, lat] = feature.geometry.coordinates;
    marks.push({
      key: sectionId,
      lineId: flat.lineId,
      sectionId,
      name: flat.section.from,
      tier: flat.tier,
      selected: flat.lineId === state.selectedLineId,
      draft: flat.section.plan_status === "draft",
      at: [lat, lon],
    });
  }
  return marks;
}

/** Leaflet 선 모양 값. */
export interface PathStyle {
  color: string;
  weight: number;
  opacity: number;
  dashArray?: string;
  lineCap?: "butt" | "round";
}

/** 신규 구간의 선 모양 — 등급은 실선·파선·점선으로, 고른 노선은 굵고 불투명하게. */
export function sectionPathStyle(tier: Tier, selected: boolean): PathStyle {
  const style = TIER_STYLE[tier];
  return {
    color: style.color,
    weight: selected ? LINE_STYLE.selectedWeight : LINE_STYLE.unselectedWeight,
    opacity: selected ? style.opacity : style.opacity * LINE_STYLE.unselectedOpacity,
    dashArray: style.dashArray ?? undefined,
    lineCap: "butt",
  };
}

/** 신규 구간 아래에 까는 어두운 테두리선. */
export function casingStyle(selected: boolean): PathStyle {
  return {
    color: COLORS.casing,
    weight: selected ? LINE_STYLE.selectedCasingWeight : LINE_STYLE.unselectedCasingWeight,
    opacity: 1,
  };
}

/** 운영 노선의 선 모양 — 배경 역할. */
export function existingPathStyle(name: string): PathStyle {
  const other = name === OTHER_RAIL_NAME;
  return {
    color: existingLineColor(name),
    weight: other ? LINE_STYLE.otherRailWeight : LINE_STYLE.existingWeight,
    opacity: other ? LINE_STYLE.otherRailOpacity : LINE_STYLE.existingOpacity,
  };
}

/** 강의 선 모양. */
export const RIVER_STYLE: PathStyle = {
  color: COLORS.river,
  weight: LINE_STYLE.riverWeight,
  opacity: 1,
  lineCap: "round",
};

function partLength(part: readonly LatLng[]): number {
  let total = 0;
  for (let i = 1; i < part.length; i += 1) total += segmentLength(part[i - 1], part[i]);
  return total;
}

function segmentLength(a: LatLng, b: LatLng): number {
  const cos = Math.cos(((a[0] + b[0]) / 2) * (Math.PI / 180));
  return Math.hypot((b[1] - a[1]) * cos, b[0] - a[0]);
}

/** 가장 긴 선의 길이 가운데 점 — 설명 상자·연도 표식을 붙이는 자리. 점이 없으면 null. */
export function midpointOf(positions: readonly (readonly LatLng[])[]): LatLng | null {
  let longest: readonly LatLng[] | null = null;
  let longestLength = -1;
  for (const part of positions) {
    if (part.length === 0) continue;
    const length = partLength(part);
    if (length > longestLength) {
      longest = part;
      longestLength = length;
    }
  }
  if (longest === null) return null;
  let remaining = longestLength / 2;
  for (let i = 1; i < longest.length; i += 1) {
    const a = longest[i - 1];
    const b = longest[i];
    const length = segmentLength(a, b);
    if (length > 0 && remaining <= length) {
      const t = remaining / length;
      return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
    }
    remaining -= length;
  }
  return longest[longest.length - 1];
}

/** 여러 선형을 모두 담는 범위 [[남, 서], [북, 동]]. 점이 없으면 null. */
export function boundsOf(all: readonly (readonly (readonly LatLng[])[])[]): [LatLng, LatLng] | null {
  let south = Infinity;
  let west = Infinity;
  let north = -Infinity;
  let east = -Infinity;
  for (const positions of all) {
    for (const part of positions) {
      for (const [lat, lon] of part) {
        south = Math.min(south, lat);
        north = Math.max(north, lat);
        west = Math.min(west, lon);
        east = Math.max(east, lon);
      }
    }
  }
  if (south === Infinity) return null;
  return [
    [south, west],
    [north, east],
  ];
}

/** 구간 상세 패널 폭 340 + 가장자리 16 + 여유 — 열린 패널 밑으로 고른 노선의 끝이 들어가지 않게 한다. */
export const DETAIL_ROOM = 380;
/** 좁은 화면에서 열린 구간 상세 판이 차지하는 높이 비율 (CSS `.slot-detail` 의 max-height 55%). */
export const SHEET_SHARE = 0.55;

/**
 * fitBounds 여백. 넓은 화면은 왼쪽 표시 설정·위 제목·아래 버튼 줄만큼 비운다.
 * 구간 상세가 열려 있으면 넓은 화면은 오른쪽 패널 폭만큼, 좁은 화면은 아래에서 올라온 판 높이만큼 비운다.
 * 닫혀 있으면 오른쪽은 가장자리만 남긴다.
 */
export function fitPadding(
  width: number,
  height: number,
  detailOpen: boolean,
): {
  paddingTopLeft: [number, number];
  paddingBottomRight: [number, number];
  maxZoom: number;
} {
  const wide = width >= WIDE_MIN_WIDTH;
  const right = detailOpen && wide ? DETAIL_ROOM : 30;
  const bottom = detailOpen && !wide ? Math.max(90, Math.round(height * SHEET_SHARE)) : 90;
  return {
    paddingTopLeft: [wide ? 290 : 30, 70],
    paddingBottomRight: [right, bottom],
    maxZoom: 13,
  };
}

/** 설명 상자에 쓸 글과 Leaflet 툴팁 클래스. */
export interface CalloutText {
  title: string;
  detail: string;
  className: string;
  /** 수립안(고시 전) 표시를 달지. */
  draft: boolean;
}

const CALLOUT_CLASS: Record<Tier, string> = { 1: "callout", 2: "callout plan", 3: "callout idea" };

/**
 * 구간 설명 상자의 내용 — "노선 · 등급" 과 개통 목표.
 * 공유 선형은 구간으로 나누지 못했으므로 구간 수를 밝히고, 개통 목표가 구간마다 다르면 그렇게 적는다.
 * 선형이 일부만 있으면(osm-partial) 그 사실도 적는다.
 */
export function calloutText(
  drawable: Pick<Drawable, "lineName" | "tier" | "shared" | "flats" | "totalSections"> & {
    partial?: boolean;
    approx?: boolean;
    draft?: boolean;
  },
): CalloutText {
  const targets = [...new Set(drawable.flats.map((flat) => flat.section.target_open))];
  const target = targets.length === 1 ? formatTargetOpen(targets[0]) : "구간마다 다름";
  const base = drawable.shared
    ? `구간 ${drawable.totalSections}개가 함께 쓰는 선형 · 개통 목표 ${target}`
    : `개통 목표 ${target}`;
  const partialDetail = drawable.partial ? `${base} · 선형 일부만 있습니다` : base;
  const detail = drawable.approx ? `개략 선형 · ${partialDetail}` : partialDetail;
  return {
    title: `${drawable.lineName} · ${tierName(drawable.tier)}`,
    detail,
    className: CALLOUT_CLASS[drawable.tier],
    draft: drawable.draft ?? false,
  };
}

/** 글자 폭 어림(px) — 한글 등 전각은 글자 크기만큼, 로마자·숫자·기호는 0.6배. */
export function estimateTextWidth(text: string, fontSize: number): number {
  let units = 0;
  for (const ch of text) units += (ch.codePointAt(0) ?? 0) >= 0x2e80 ? 1 : 0.6;
  return units * fontSize;
}

/** 설명 상자의 어림 크기 — 글꼴 14px/12px, 안쪽 여백·테두리 포함. */
export function calloutBoxSize(text: CalloutText): { w: number; h: number } {
  return {
    w: Math.ceil(Math.max(estimateTextWidth(text.title, 14) * 1.05, estimateTextWidth(text.detail, 12)) + 28),
    h: 58,
  };
}

/** Leaflet 툴팁을 놓는 방향과 어긋남. */
export interface Placement {
  direction: "left" | "right" | "top" | "bottom";
  offset: [number, number];
}

const EDGE = 8;
/** 위쪽 제목 줄 아래부터 쓴다. */
const TOP_CLEAR = 56;

/**
 * 설명 상자를 놓을 방향. 차례(index)에 따라 오른쪽·왼쪽을 번갈아 고르되,
 * 화면 밖으로 나가면 반대쪽으로 뒤집고, 좌우 어느 쪽에도 못 놓으면(휴대폰 폭) 위·아래에 놓는다.
 */
export function calloutPlacement(
  point: ScreenPoint,
  size: ScreenPoint,
  box: { w: number; h: number },
  index: number,
): Placement {
  const wide = size.x >= WIDE_MIN_WIDTH;
  const gapX = wide ? 70 : 16;
  const gapY = wide ? 40 : 28;
  const fitsRight = point.x + gapX + box.w <= size.x - EDGE;
  const fitsLeft = point.x - gapX - box.w >= EDGE;
  const preferLeft = index % 2 === 1;
  const side = preferLeft ? (fitsLeft ? "left" : fitsRight ? "right" : null) : fitsRight ? "right" : fitsLeft ? "left" : null;
  if (side !== null) {
    // 시안: 오른쪽 상자는 위로, 왼쪽 상자는 아래로 비껴 놓는다. 위가 모자라면 아래로.
    let dy = side === "right" ? -gapY : gapY;
    if (point.y + dy - box.h / 2 < TOP_CLEAR) dy = gapY;
    return { direction: side, offset: [side === "right" ? gapX : -gapX, dy] };
  }
  const half = box.w / 2;
  const center = Math.min(Math.max(point.x, EDGE + half), Math.max(EDGE + half, size.x - EDGE - half));
  const dx = Math.round(center - point.x);
  if (point.y - gapY - box.h >= TOP_CLEAR) return { direction: "top", offset: [dx, -gapY] };
  return { direction: "bottom", offset: [dx, gapY] };
}

/**
 * 설명 상자 여럿을 차례로 놓는다. 먼저 calloutPlacement 의 자리를 쓰고, 앞서 놓인 상자와 겹치거나
 * 열린 구간 상세 자리(room: 오른쪽·아래에서 비울 px)로 들어가면 쓸 수 있는 칸 안에서 겹치지 않는
 * 다른 자리(좌우 위·아래, 위, 아래 — 간격을 넓혀 가며)를 찾는다. 그런 자리가 없으면 처음 자리를 쓴다.
 */
export function placeCallouts(
  items: readonly { point: ScreenPoint; box: { w: number; h: number } }[],
  size: ScreenPoint,
  room: { right: number; bottom: number } = { right: 0, bottom: 0 },
): Placement[] {
  const wide = size.x >= WIDE_MIN_WIDTH;
  const gapX = wide ? 70 : 16;
  const gapY = wide ? 40 : 28;
  const taken: Box[] = [];
  const inside = (b: Box) =>
    b.x >= EDGE &&
    b.x + b.w <= size.x - room.right - EDGE &&
    b.y >= TOP_CLEAR &&
    b.y + b.h <= size.y - room.bottom - EDGE;
  // 열린 판·패널이 덮는 자리 — 처음 자리가 여기로 들어가도 다른 자리를 찾는다
  const covered = (b: Box) => b.x + b.w > size.x - room.right || b.y + b.h > size.y - room.bottom;
  return items.map(({ point, box }, index) => {
    const base = calloutPlacement(point, size, box, index);
    const free = (p: Placement) => !taken.some((t) => overlaps(t, calloutBox(point, box, p)));
    let chosen = base;
    if (!free(base) || covered(calloutBox(point, box, base))) {
      const half = box.w / 2;
      const center = Math.min(Math.max(point.x, EDGE + half), Math.max(EDGE + half, size.x - EDGE - half));
      const dx = Math.round(center - point.x);
      const candidates: Placement[] = [];
      for (const k of [1, 2, 3]) {
        const dy = gapY * k;
        candidates.push(
          { direction: "right", offset: [gapX, -dy] },
          { direction: "right", offset: [gapX, dy] },
          { direction: "left", offset: [-gapX, dy] },
          { direction: "left", offset: [-gapX, -dy] },
          { direction: "top", offset: [dx, -dy] },
          { direction: "bottom", offset: [dx, dy] },
        );
      }
      chosen = candidates.find((p) => inside(calloutBox(point, box, p)) && free(p)) ?? base;
    }
    taken.push(calloutBox(point, box, chosen));
    return chosen;
  });
}

/** 놓인 설명 상자가 차지하는 자리 — 역 이름표가 피한다. */
export function calloutBox(point: ScreenPoint, box: { w: number; h: number }, placement: Placement): Box {
  const [dx, dy] = placement.offset;
  switch (placement.direction) {
    case "right":
      return { x: point.x + dx, y: point.y + dy - box.h / 2, w: box.w, h: box.h };
    case "left":
      return { x: point.x + dx - box.w, y: point.y + dy - box.h / 2, w: box.w, h: box.h };
    case "top":
      return { x: point.x + dx - box.w / 2, y: point.y + dy - box.h, w: box.w, h: box.h };
    default:
      return { x: point.x + dx - box.w / 2, y: point.y + dy, w: box.w, h: box.h };
  }
}

/** 점에서 선형까지의 가장 가까운 거리(m). 좁은 범위라 평면 어림으로 잰다. */
export function distanceToLinesM(lat: number, lon: number, positions: readonly (readonly LatLng[])[]): number {
  const cos = Math.cos(lat * (Math.PI / 180));
  const toXY = (p: LatLng): [number, number] => [(p[1] - lon) * cos * M_PER_DEG, (p[0] - lat) * M_PER_DEG];
  let best = Infinity;
  for (const part of positions) {
    if (part.length === 1) {
      const [x, y] = toXY(part[0]);
      best = Math.min(best, Math.hypot(x, y));
    }
    for (let i = 1; i < part.length; i += 1) {
      const [ax, ay] = toXY(part[i - 1]);
      const [bx, by] = toXY(part[i]);
      const dx = bx - ax;
      const dy = by - ay;
      const lengthSq = dx * dx + dy * dy;
      const t = lengthSq === 0 ? 0 : Math.min(1, Math.max(0, -(ax * dx + ay * dy) / lengthSq));
      best = Math.min(best, Math.hypot(ax + dx * t, ay + dy * t));
    }
  }
  return best;
}

/** 고른 노선 가까이의 운영 역 — 이름표를 붙일 자리. */
export interface MapStation {
  name: string;
  /** 이름표 글자 — 위치 미정 경유지는 「노선도 이름 · 위치 미정」. */
  label: string;
  /** 위치 미정 경유지인지 (자리는 임시로 운영 역 좌표). */
  undecided: boolean;
  lat: number;
  lon: number;
  /** 이 역에서 만나는 기존 노선 이름(existing.geojson 의 name). 모르는 표기는 뺀다. */
  lineNames: string[];
}

/**
 * 구간의 nearby_stations 를 운영 역 좌표와 잇는다.
 * 같은 이름이 여럿이면 그 구간 선형에 가장 가까운 역을 고르고, 좌표가 없거나
 * `STATION_MATCH_MAX_M` 보다 멀면 싣지 않는다(짐작하지 않는다). 같은 역은 한 번만 싣는다.
 */
export function resolveStations(
  drawables: readonly Pick<Drawable, "flats" | "positions">[],
  existing: readonly ExistingStation[],
): MapStation[] {
  const byName = new Map<string, ExistingStation[]>();
  for (const station of existing) {
    const same = byName.get(station.name);
    if (same) same.push(station);
    else byName.set(station.name, [station]);
  }
  const found = new Map<string, MapStation>();
  for (const drawable of drawables) {
    for (const flat of drawable.flats) {
      for (const nearby of flat.section.nearby_stations) {
        let entry = found.get(nearby.station);
        if (entry === undefined) {
          let best: ExistingStation | null = null;
          let bestDistance = Infinity;
          for (const candidate of byName.get(nearby.station) ?? []) {
            const distance = distanceToLinesM(candidate.lat, candidate.lon, drawable.positions);
            if (distance < bestDistance) {
              best = candidate;
              bestDistance = distance;
            }
          }
          if (best === null || bestDistance > STATION_MATCH_MAX_M) continue;
          const undecided = nearby.position === "undecided";
          const label = undecided ? undecidedLabel(nearby.plan_name ?? best.name) : best.name;
          entry = { name: best.name, label, undecided, lat: best.lat, lon: best.lon, lineNames: [] };
          found.set(nearby.station, entry);
        }
        for (const csvName of nearby.lines) {
          const name = existingLineNameOf(csvName);
          if (name !== null && !entry.lineNames.includes(name)) entry.lineNames.push(name);
        }
      }
    }
  }
  return [...found.values()];
}

/** 역 이름표의 어림 크기 — 글꼴 12.5px, 좌우 여백 7px. */
export function stationLabelSize(name: string): { w: number; h: number } {
  return { w: Math.ceil(estimateTextWidth(name, 12.5) + 16), h: 20 };
}

function overlaps(a: Box, b: Box): boolean {
  return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
}

/** 이름표와 역 점 사이 간격(px). */
export const STATION_LABEL_GAP = 7;

/**
 * 역 이름표를 놓는다 — 이름 → 방향, 숨기면 null.
 * 확대 단계가 `LABEL_MIN_ZOOM` 보다 낮으면 모두 숨긴다. 그 밖에는 만나는 기존 노선이 많은 역부터
 * 자리를 잡고(오른쪽 → 왼쪽), 먼저 놓인 이름표·`occupied`(설명 상자)와 겹치거나 화면 밖이면 숨긴다.
 */
export function placeStationLabels(
  stations: readonly { name: string; lineCount: number; point: ScreenPoint }[],
  size: ScreenPoint,
  zoom: number,
  occupied: readonly Box[] = [],
): Map<string, "left" | "right" | null> {
  const result = new Map<string, "left" | "right" | null>();
  for (const station of stations) result.set(station.name, null);
  if (zoom < LABEL_MIN_ZOOM) return result;
  const taken: Box[] = [...occupied];
  const ordered = stations
    .map((station, index) => ({ station, index }))
    .sort((a, b) => b.station.lineCount - a.station.lineCount || a.index - b.index);
  for (const { station } of ordered) {
    const { w, h } = stationLabelSize(station.name);
    const y = station.point.y - h / 2;
    const candidates: ["left" | "right", Box][] = [
      ["right", { x: station.point.x + STATION_LABEL_GAP, y, w, h }],
      ["left", { x: station.point.x - STATION_LABEL_GAP - w, y, w, h }],
    ];
    for (const [direction, box] of candidates) {
      if (box.x < 0 || box.x + box.w > size.x) continue;
      if (taken.some((other) => overlaps(box, other))) continue;
      taken.push(box);
      result.set(station.name, direction);
      break;
    }
  }
  return result;
}
