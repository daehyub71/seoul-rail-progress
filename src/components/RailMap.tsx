"use client";

/**
 * RailMap — 지도 (레인 A, F1·F2·F6 표식·F13).
 *
 * 타일 없이 벡터만 그린다: 강 → 운영 노선(캔버스) → 신규 구간(등급별 선 모양) → 고른 노선의 역·설명 상자.
 * 무엇을 어떤 모양으로 그릴지는 `map/mapLogic.ts` 의 순수 함수가 정한다.
 *
 * SSR 금지: RailApp 이 `next/dynamic` 의 `ssr: false` 로 불러온다. 다른 곳에서 직접 가져오지 않는다.
 */
import "leaflet/dist/leaflet.css";

import L from "leaflet";
import { useEffect, useMemo, useReducer, useRef, useState } from "react";
import { CircleMarker, MapContainer, Marker, Polyline, Tooltip, useMap, useMapEvents, ZoomControl } from "react-leaflet";

import { CHANGE_MARK_BADGE } from "@/lib/changes";
import { COLORS } from "@/lib/colors";
import { isExistingVisible } from "@/lib/layers";
import { targetYear } from "@/lib/lines";
import type { Tier } from "@/lib/types";

import {
  boundsOf,
  buildDrawables,
  haloStyleOf,
  buildStationMarks,
  calloutBox,
  calloutBoxSize,
  placeCallouts,
  calloutText,
  casingStyle,
  type Drawable,
  DETAIL_ROOM,
  existingPathStyle,
  featureLatLngs,
  fitPadding,
  LABEL_MIN_ZOOM,
  type LatLng,
  type MapStation,
  midpointOf,
  placeStationLabels,
  resolveStations,
  RIVER_STYLE,
  sectionPathStyle,
  SHEET_SHARE,
  STATION_LABEL_GAP,
  toLatLngs,
  WIDE_MIN_WIDTH,
} from "./map/mapLogic";
import type { RailMapProps } from "./props";
import styles from "./RailMap.module.css";

/** 처음 보이는 범위 — 시안과 같다. */
const INITIAL_CENTER: LatLng = [37.5, 126.95];
const INITIAL_ZOOM = 10.5;

/** 가는 선도 누르기 쉽게 보이지 않는 굵은 선을 위에 얹는다. */
const HIT_STYLE = { color: COLORS.casing, weight: 18, opacity: 0 };
/** 툴팁만 붙이는 보이지 않는 점. */
const ANCHOR_STYLE = { opacity: 0, fillOpacity: 0, weight: 0 };

const ENTITIES: Record<string, string> = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

/** 표식 안에 넣는 글자는 HTML 로 해석되지 않게 바꾼다. */
function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (ch) => ENTITIES[ch]);
}

/**
 * 가까운 기존 역 표식 — 흰 점, 여러 기존 노선과 만나면 주황 고리.
 * Leaflet 마커라 Tab 으로 들어가고 Enter 로 누른다(keyboard 기본값). 이름은 숨은 글자로 준다.
 */
function stationIcon(name: string, ring: boolean): L.DivIcon {
  return L.divIcon({
    className: "stn-hit",
    iconSize: [14, 14],
    iconAnchor: [7, 7],
    html: `<span class="stn-dot"${ring ? ' data-ring="true"' : ""}></span><span class="visually-hidden">${escapeHtml(name)}</span>`,
  });
}

/** 점 구간의 역 표식 — 등급에 따라 고리의 선 모양(실선 · 파선 · 점선)이 다르다. */
function pointIcon(name: string, tier: Tier, draft: boolean): L.DivIcon {
  const draftNote = draft ? " · 수립안(고시 전)" : "";
  return L.divIcon({
    className: "stn-hit",
    iconSize: [16, 16],
    iconAnchor: [8, 8],
    html: `<span class="stn-dot stn-point" data-tier="${tier}"></span><span class="visually-hidden">${escapeHtml(name)} 역 표식${draftNote}</span>`,
  });
}

/**
 * 표식을 누르는 처리 — Leaflet 은 표식에서 Enter 를 눌러도 click 을 내지 않으므로(keypress 만 낸다)
 * 키보드로도 같은 일을 하게 둘을 함께 건다.
 */
function onPress(action: () => void): L.LeafletEventHandlerFnMap {
  return {
    click: action,
    keypress: (event: L.LeafletKeyboardEvent) => {
      if (event.originalEvent.key === "Enter") action();
    },
  };
}

/** 툴팁을 붙일 자리 — react-leaflet 의 Tooltip 은 레이어 안에서만 붙는다. */
function Anchor({ at, children }: { at: LatLng; children: React.ReactNode }) {
  return (
    <CircleMarker center={at} radius={1} pathOptions={ANCHOR_STYLE} interactive={false}>
      {children}
    </CircleMarker>
  );
}

function MapLayers({ sections, sectionFeatures, existing, stations, state, dispatch }: RailMapProps) {
  // 지도를 옮기거나 확대하면 이름표 자리를 다시 잡는다.
  const [, refresh] = useReducer((n: number) => n + 1, 0);
  const map = useMapEvents({ moveend: refresh, zoomend: refresh, resize: refresh });
  // 눌러서 펼친 기존 역의 상자 — 화면 상태라서 여기서만 든다
  const [openStation, setOpenStation] = useState<string | null>(null);
  // 운영 노선은 선이 많아 캔버스로 그린다.
  const canvas = useMemo(() => L.canvas({ padding: 0.4 }), []);

  const existingLayers = useMemo(
    () =>
      existing.features.map((feature) => ({
        kind: feature.properties.kind,
        name: feature.properties.name,
        positions: toLatLngs(feature.geometry.coordinates),
      })),
    [existing],
  );
  const drawables = useMemo(
    () => buildDrawables(sections, sectionFeatures, state),
    [sections, sectionFeatures, state],
  );
  const selected = drawables.filter((drawable) => drawable.selected);
  const selectedStations = useMemo(
    () => resolveStations(drawables.filter((drawable) => drawable.selected), stations.existing),
    [drawables, stations],
  );
  const pointMarks = useMemo(
    () => buildStationMarks(sections, sectionFeatures, state),
    [sections, sectionFeatures, state],
  );

  const zoom = map.getZoom();
  const size = map.getSize();
  const showLabels = zoom >= LABEL_MIN_ZOOM;

  // 설명 상자 — 고른 노선의 구간 가운데. 화면 밖으로 나가지 않게 방향을 정한다.
  // 같은 노선의 구간 상자끼리 겹치지 않게 차례로 놓는다(placeCallouts).
  const calloutItems = selected.flatMap((drawable) => {
    const at = midpointOf(drawable.positions);
    if (at === null) return [];
    const text = calloutText(drawable);
    return [
      {
        key: drawable.key,
        at,
        text,
        change: drawable.change ?? null,
        box: calloutBoxSize(text),
        point: map.latLngToContainerPoint(at),
      },
    ];
  });
  // 구간 상세가 열려 있으면 넓은 화면은 오른쪽 패널, 좁은 화면은 아래 판 자리를 비운다.
  const detailOpen = state.selectedSectionId !== null;
  const wide = size.x >= WIDE_MIN_WIDTH;
  const placements = placeCallouts(calloutItems, size, {
    right: detailOpen && wide ? DETAIL_ROOM : 0,
    bottom: detailOpen && !wide ? Math.round(size.y * SHEET_SHARE) : 0,
  });
  const callouts = calloutItems.map((item, index) => ({
    key: item.key,
    at: item.at,
    text: item.text,
    change: item.change,
    placement: placements[index],
    box: calloutBox(item.point, item.box, placements[index]),
  }));

  // 역 이름표 — 여러 기존 노선과 만나는 역이 먼저 자리를 잡고, 겹치면 숨긴다.
  const labelSides = placeStationLabels(
    selectedStations.map((station) => ({
      name: station.label,
      lineCount: station.lineNames.length,
      point: map.latLngToContainerPoint([station.lat, station.lon]),
    })),
    size,
    zoom,
    callouts.map((callout) => callout.box),
  );

  const onSelect = (drawable: Drawable) => () => {
    if (drawable.sectionId === null) dispatch({ type: "line/select", lineId: drawable.lineId });
    else dispatch({ type: "section/select", lineId: drawable.lineId, sectionId: drawable.sectionId });
  };

  // 가까운 기존 역을 누르면 만나는 노선 이름을 상자로 보이고, 그 노선들을 켠다. 환승역이라고 단정하지 않는다.
  const pressStation = (station: MapStation) => {
    setOpenStation(station.name);
    for (const name of station.lineNames) dispatch({ type: "existing/set", name, on: true });
  };
  const opened = selectedStations.find((station) => station.name === openStation) ?? null;

  return (
    <>
      {existingLayers
        .filter((layer) => layer.kind === "river")
        .map((layer, index) => (
          <Polyline
            key={`river-${index}`}
            positions={layer.positions}
            pathOptions={RIVER_STYLE}
            renderer={canvas}
            interactive={false}
          />
        ))}
      {existingLayers
        .filter((layer) => layer.kind === "line" && isExistingVisible(state, layer.name))
        .map((layer) => (
          <Polyline
            key={`existing-${layer.name}`}
            positions={layer.positions}
            pathOptions={existingPathStyle(layer.name)}
            renderer={canvas}
            interactive={false}
          />
        ))}

      {/* 고른 노선이 뒤에 온다. key 에 고름 여부를 넣어 다시 붙이므로 고른 노선이 맨 위에 그려진다. */}
      {drawables.map((drawable) => {
        const prefix = `${drawable.selected ? "on" : "off"}-${drawable.key}`;
        // 변경 표식의 번짐 선 — 테두리 선 위, 등급 선 밑에 깐다. 고른 구간이면 더 진하다.
        const pickedSection = drawable.flats.some((flat) => flat.section.id === state.selectedSectionId);
        const halo = haloStyleOf(drawable.change, pickedSection);
        return [
          <Polyline
            key={`${prefix}-casing`}
            positions={drawable.positions}
            pathOptions={casingStyle(drawable.selected)}
            interactive={false}
          />,
          halo === null ? null : (
            <Polyline
              key={`${prefix}-halo`}
              positions={drawable.positions}
              pathOptions={halo}
              interactive={false}
            />
          ),
          <Polyline
            key={`${prefix}-line`}
            positions={drawable.positions}
            pathOptions={sectionPathStyle(drawable.tier, drawable.selected)}
            interactive={false}
          />,
          <Polyline
            key={`${prefix}-hit`}
            positions={drawable.positions}
            pathOptions={HIT_STYLE}
            eventHandlers={{ click: onSelect(drawable) }}
          />,
        ];
      })}

      {/* 고르지 않은 구간의 개통 목표 연도 표식 (F13). 공유 선형은 구간을 가릴 수 없어 붙이지 않는다. */}
      {showLabels &&
        drawables.map((drawable) => {
          if (drawable.selected || drawable.shared) return null;
          const year = targetYear(drawable.flats[0].section.target_open);
          const at = midpointOf(drawable.positions);
          if (year === null || at === null) return null;
          return (
            <Anchor key={`year-${drawable.key}`} at={at}>
              <Tooltip permanent direction="center" className="year-mark">
                {year}
              </Tooltip>
            </Anchor>
          );
        })}

      {/* 고른 노선 가까이의 운영 역 — 흰 점, 여러 기존 노선과 만나면 주황 고리. 누르면 만나는 노선을 켠다. */}
      {selectedStations.map((station) => {
        const ring = station.lineNames.length >= 2;
        const side = labelSides.get(station.label) ?? null;
        return (
          <Marker
            key={`station-${station.name}-${side}`}
            position={[station.lat, station.lon]}
            icon={stationIcon(station.label, ring)}
            eventHandlers={onPress(() => pressStation(station))}
          >
            {side !== null && (
              <Tooltip
                permanent
                direction={side}
                offset={[side === "right" ? STATION_LABEL_GAP : -STATION_LABEL_GAP, 0]}
                className={station.undecided ? "pill undecided" : "pill"}
              >
                {station.label}
              </Tooltip>
            )}
          </Marker>
        );
      })}
      {opened !== null && (
        <Anchor key={`station-box-${opened.name}`} at={[opened.lat, opened.lon]}>
          <Tooltip permanent direction="top" offset={[0, -12]} className="callout station-box">
            <b>{opened.label}</b>
            {opened.undecided && (
              <span className="undecided-note">
                수립안 노선도에 이름만 있고 역 위치는 정해지지 않았습니다. 점은 기존 {opened.name}역 자리에 임시로 그렸습니다.
              </span>
            )}
            <span>
              {opened.lineNames.length > 0
                ? `만나는 노선 ${opened.lineNames.join(" · ")} — 지도에 켰습니다`
                : "만나는 기존 노선 이름을 알 수 없습니다"}
            </span>
          </Tooltip>
        </Anchor>
      )}

      {/* 역 하나짜리 구간의 표식 — 등급 고리와 이름표. 누르면 그 구간을 고른다. */}
      {pointMarks.map((mark) => (
        <Marker
          key={`point-${mark.key}`}
          position={mark.at}
          icon={pointIcon(mark.name, mark.tier, mark.draft)}
          eventHandlers={onPress(() =>
            dispatch({ type: "section/select", lineId: mark.lineId, sectionId: mark.sectionId }),
          )}
        >
          <Tooltip permanent direction="right" offset={[STATION_LABEL_GAP, 0]} className="pill">
            {mark.name}
          </Tooltip>
        </Marker>
      ))}

      {callouts.map(({ key, at, text, change, placement }) => (
        // 방향·어긋남은 툴팁을 만들 때만 정해지므로 바뀌면 다시 붙인다.
        <Anchor key={`callout-${key}-${placement.direction}-${placement.offset.join(",")}`} at={at}>
          <Tooltip permanent direction={placement.direction} offset={placement.offset} className={text.className}>
            <b>{text.title}</b>
            {change !== null && (
              <span className="chg-badge" data-kind={change}>
                {CHANGE_MARK_BADGE[change]}
              </span>
            )}
            {text.draft && <span className="chg-badge" data-kind="draft">수립안 · 고시 전</span>}
            <span>{text.detail}</span>
          </Tooltip>
        </Anchor>
      ))}
    </>
  );
}

/**
 * 고른 노선이 바뀌면 그 노선의 선형 전체가 보이게 범위를 맞춘다.
 * 구간 상세가 열려 있는지는 맞출 때의 값만 쓴다 — 패널을 여닫을 때마다 지도가 움직이지 않게 한다.
 */
function FitToLine({
  sectionFeatures,
  lineId,
  detailOpen,
}: {
  sectionFeatures: RailMapProps["sectionFeatures"];
  lineId: string | null;
  detailOpen: boolean;
}) {
  const map = useMap();
  const bounds = useMemo(
    () =>
      lineId === null
        ? null
        : boundsOf(
            sectionFeatures.features
              .filter((feature) => feature.properties.line_id === lineId)
              .map(featureLatLngs),
          ),
    [sectionFeatures, lineId],
  );
  const detailRef = useRef(detailOpen);
  useEffect(() => {
    detailRef.current = detailOpen;
  }, [detailOpen]);
  useEffect(() => {
    // 선형이 없는 노선은 지도에 없으므로 범위를 그대로 둔다.
    if (bounds === null) return;
    const size = map.getSize();
    map.fitBounds(bounds, fitPadding(size.x, size.y, detailRef.current));
  }, [map, bounds]);
  return null;
}

export default function RailMap(props: RailMapProps) {
  return (
    <div className="stage-map" role="application" aria-label="수도권 철도 지도">
      <MapContainer
        className={styles.map}
        center={INITIAL_CENTER}
        zoom={INITIAL_ZOOM}
        zoomSnap={0.25}
        minZoom={9}
        maxZoom={15}
        zoomControl={false}
        attributionControl={false}
      >
        <ZoomControl position="bottomright" />
        <MapLayers {...props} />
        <FitToLine
          sectionFeatures={props.sectionFeatures}
          lineId={props.state.selectedLineId}
          detailOpen={props.state.selectedSectionId !== null}
        />
      </MapContainer>
    </div>
  );
}
