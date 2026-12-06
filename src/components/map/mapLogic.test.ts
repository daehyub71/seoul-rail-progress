import { describe, expect, it } from "vitest";

import { CHANGE_COLORS, CHANGE_HALO, COLORS, LINE_STYLE } from "@/lib/colors";
import { createLayerState } from "@/lib/layers";
import { flattenSections } from "@/lib/lines";
import { TEST_DATA, TEST_LINES, makeSection } from "@/lib/testdata";

import {
  boundsOf,
  buildDrawables,
  buildStationMarks,
  featureLatLngs,
  calloutBox,
  calloutPlacement,
  placeCallouts,
  calloutText,
  casingStyle,
  distanceToLinesM,
  estimateTextWidth,
  existingPathStyle,
  haloStyleOf,
  fitPadding,
  LABEL_MIN_ZOOM,
  midpointOf,
  placeStationLabels,
  resolveStations,
  sectionPathStyle,
  toLatLngs,
} from "./mapLogic";

const SECTIONS = flattenSections(TEST_LINES);
const FEATURES = TEST_DATA.sectionFeatures;

describe("toLatLngs", () => {
  it("[경도, 위도] 를 [위도, 경도] 로 뒤집는다", () => {
    expect(toLatLngs([[[131, 37], [131.5, 37.2]]])).toEqual([[[37, 131], [37.2, 131.5]]]);
  });
});

describe("buildDrawables", () => {
  it("선형이 있고 보이는 구간만 그린다 — 고른 노선이 맨 뒤(위)에 온다", () => {
    const list = buildDrawables(SECTIONS, FEATURES, createLayerState({ selectedLineId: "garam" }));
    expect(list.map((d) => d.key)).toEqual(["naru", "garam-1"]);
    expect(list[1]).toMatchObject({ lineId: "garam", sectionId: "garam-1", tier: 1, selected: true, shared: false });
    expect(list[1].positions[0][0]).toEqual([37.0, 131.0]);
  });

  it("공유 선형은 구간 id 가 없고 구간 수를 싣는다", () => {
    const [naru] = buildDrawables(SECTIONS, FEATURES, createLayerState({ selectedLineId: "garam" }));
    expect(naru).toMatchObject({ sectionId: null, shared: true, totalSections: 2, tier: 1, selected: false });
    expect(naru.flats.map((f) => f.section.id)).toEqual(["naru-1", "naru-2"]);
  });

  it("등급을 끄면 그 구간은 빠진다", () => {
    const state = createLayerState({ tiers: { 1: false, 2: true, 3: true } });
    expect(buildDrawables(SECTIONS, FEATURES, state)).toEqual([]);
  });

  it("연도 필터: 공유 선형은 하나라도 보이면 그리고, 보이는 구간만 센다", () => {
    const state = createLayerState({ yearMax: 2027, includeUndated: false });
    const list = buildDrawables(SECTIONS, FEATURES, state);
    expect(list.map((d) => d.key)).toEqual(["naru"]);
    expect(list[0].flats.map((f) => f.section.id)).toEqual(["naru-1"]);
    expect(list[0].totalSections).toBe(2);
  });

  it("공유 선형의 등급은 보이는 구간 가운데 가장 앞선 등급이다", () => {
    const lines = [
      {
        ...TEST_LINES[1],
        sections: [
          { ...TEST_LINES[1].sections[0], stage: 1 as const },
          { ...TEST_LINES[1].sections[1], stage: 3 as const },
        ],
      },
    ];
    const [naru] = buildDrawables(flattenSections(lines), FEATURES, createLayerState());
    expect(naru.tier).toBe(2);
    const onlyIdea = buildDrawables(
      flattenSections(lines),
      FEATURES,
      createLayerState({ tiers: { 1: true, 2: false, 3: true } }),
    );
    expect(onlyIdea[0].tier).toBe(3);
  });

  it("lines.json 에 없는 구간의 선형은 그리지 않는다", () => {
    expect(buildDrawables([], FEATURES, createLayerState())).toEqual([]);
  });
});

describe("선 모양", () => {
  it("고른 노선: 굵기 7 · 불투명, 등급 ① 주황 실선", () => {
    expect(sectionPathStyle(1, true)).toEqual({
      color: COLORS.amber,
      weight: 7,
      opacity: 1,
      dashArray: undefined,
      lineCap: "butt",
    });
  });

  it("고르지 않은 노선: 굵기 2.5 · 반투명", () => {
    expect(sectionPathStyle(1, false)).toMatchObject({ weight: 2.5, opacity: 0.5 });
  });

  it("등급마다 선 모양이 다르다 — 색에만 기대지 않는다 (N4)", () => {
    const dashes = [1, 2, 3].map((tier) => sectionPathStyle(tier as 1 | 2 | 3, true).dashArray);
    expect(new Set(dashes).size).toBe(3);
    expect(dashes[0]).toBeUndefined();
    expect(sectionPathStyle(2, true).color).toBe(COLORS.amberPale);
    expect(sectionPathStyle(3, true).opacity).toBeLessThan(sectionPathStyle(2, true).opacity);
    expect(sectionPathStyle(3, false).opacity).toBeLessThan(sectionPathStyle(2, false).opacity);
  });

  it("테두리선은 바탕색, 고른 노선이 더 굵다", () => {
    expect(casingStyle(true)).toMatchObject({ color: COLORS.casing, weight: LINE_STYLE.selectedCasingWeight });
    expect(casingStyle(false)).toMatchObject({ color: COLORS.casing, weight: LINE_STYLE.unselectedCasingWeight });
  });

  it("기존 노선: 노선색 · 굵기 1.6 · 반투명 0.5, 기타 철도는 더 가늘고 옅게", () => {
    expect(existingPathStyle("2호선")).toEqual({ color: "#00A84D", weight: 1.6, opacity: 0.5 });
    expect(existingPathStyle("기타 철도")).toMatchObject({ weight: 1, opacity: 0.35 });
  });
});

describe("midpointOf", () => {
  it("가장 긴 선의 길이 가운데 점", () => {
    const mid = midpointOf([
      [[37, 131], [37, 131.001]],
      [[37.1, 131], [37.1, 131.01], [37.1, 131.04]],
    ]);
    expect(mid?.[0]).toBeCloseTo(37.1, 6);
    expect(mid?.[1]).toBeCloseTo(131.02, 6);
  });

  it("점이 없으면 null", () => {
    expect(midpointOf([])).toBeNull();
    expect(midpointOf([[]])).toBeNull();
  });
});

describe("boundsOf", () => {
  it("남서·북동 모서리", () => {
    expect(boundsOf([[[[37, 131], [37.2, 131.5]]], [[[36.9, 131.1]]]])).toEqual([
      [36.9, 131],
      [37.2, 131.5],
    ]);
  });

  it("점이 없으면 null", () => {
    expect(boundsOf([])).toBeNull();
  });
});

describe("fitPadding", () => {
  it("넓은 화면은 왼쪽 패널·위 제목·아래 버튼 줄만큼 비운다", () => {
    const wide = fitPadding(1200, 700, false);
    expect(wide.paddingTopLeft[0]).toBeGreaterThanOrEqual(280);
    expect(wide.paddingBottomRight[1]).toBeGreaterThanOrEqual(90);
    expect(wide.maxZoom).toBe(13);
  });

  it("구간 상세 패널이 열려 있으면 오른쪽 여백을 패널 폭(340) 이상으로 준다 — 닫혀 있으면 그만큼 비우지 않는다", () => {
    expect(fitPadding(1400, 700, true).paddingBottomRight[0]).toBeGreaterThanOrEqual(370);
    expect(fitPadding(800, 700, true).paddingBottomRight[0]).toBeGreaterThanOrEqual(370);
    expect(fitPadding(1400, 700, false).paddingBottomRight[0]).toBeLessThan(370);
  });

  it("휴대폰 폭에서 구간 상세는 아래에서 올라오는 판이라, 열려 있으면 아래 여백을 판 높이(55%)만큼 준다", () => {
    expect(fitPadding(390, 600, true).paddingBottomRight[1]).toBeGreaterThanOrEqual(330);
    expect(fitPadding(390, 600, false).paddingBottomRight[1]).toBe(90);
  });

  it("휴대폰 폭은 좌우를 조금만, 아래 버튼 줄은 그대로 비운다", () => {
    const narrow = fitPadding(390, 600, false);
    expect(narrow.paddingTopLeft[0]).toBeLessThanOrEqual(40);
    expect(narrow.paddingBottomRight[1]).toBeGreaterThanOrEqual(90);
  });
});

describe("선형 일부(osm-partial)와 역 표식(point)", () => {
  const PARTIAL_LINE: [number, number][] = [
    [127.0, 37.0],
    [127.01, 37.0],
  ];
  const features = {
    type: "FeatureCollection" as const,
    features: [
      {
        type: "Feature" as const,
        geometry: { type: "MultiLineString" as const, coordinates: [PARTIAL_LINE] },
        properties: { geometry_kind: "osm-partial" as const, line_id: "pl", section_id: "pl-1" },
      },
      {
        type: "Feature" as const,
        geometry: { type: "Point" as const, coordinates: [127.02, 37.01] as [number, number] },
        properties: { geometry_kind: "point" as const, line_id: "pl", section_id: "pl-2" },
      },
    ],
  };
  const sections = flattenSections([
    {
      id: "pl",
      name: "부분선",
      videos: [],
      sections: [
        makeSection("pl-1", 5, "2028", { geometry_kind: "osm-partial", osm_name: "부분선" }),
        makeSection("pl-2", 5, null, { geometry_kind: "point", from: "예역", to: "예역" }),
      ],
    },
  ]);

  it("선형 일부는 그 선을 그대로 그리고 표시 상태를 붙인다", () => {
    const drawables = buildDrawables(sections, features, createLayerState({ selectedLineId: "pl" }));
    const partial = drawables.find((d) => d.key === "pl-1");
    expect(partial?.partial).toBe(true);
    expect(partial?.selected).toBe(true);
    expect(partial?.positions[0][0]).toEqual([37.0, 127.0]);
  });

  it("점 구간은 선으로 그리지 않고, 역 표식으로 따로 모은다", () => {
    const drawables = buildDrawables(sections, features, createLayerState({ selectedLineId: "pl" }));
    expect(drawables.map((d) => d.key)).toEqual(["pl-1"]);
    const marks = buildStationMarks(sections, features, createLayerState({ selectedLineId: "pl" }));
    expect(marks).toHaveLength(1);
    expect(marks[0]).toMatchObject({ sectionId: "pl-2", lineId: "pl", name: "예역", tier: 1, selected: true });
    expect(marks[0].at).toEqual([37.01, 127.02]);
  });

  it("점 표식도 등급 필터를 따른다 — 가려진 등급은 싣지 않는다", () => {
    const marks = buildStationMarks(sections, features, createLayerState({ tiers: { 1: false, 2: true, 3: true } }));
    expect(marks).toHaveLength(0);
  });

  it("featureLatLngs: 점은 [위도, 경도] 한 점짜리 선으로 바꾼다", () => {
    expect(featureLatLngs(features.features[1])).toEqual([[[37.01, 127.02]]]);
    expect(featureLatLngs(features.features[0])).toEqual([[[37.0, 127.0], [37.0, 127.01]]]);
  });

  it("설명 상자는 선형 일부임을 밝힌다", () => {
    const [partial] = buildDrawables(sections, features, createLayerState({ selectedLineId: "pl" }));
    expect(calloutText(partial).detail).toContain("선형 일부만 있습니다");
  });
});

describe("calloutText", () => {
  const drawables = buildDrawables(SECTIONS, FEATURES, createLayerState({ selectedLineId: "garam" }));
  const naru = drawables[0];
  const garam = drawables[1];

  it("노선 · 등급과 개통 목표", () => {
    expect(calloutText(garam)).toEqual({
      title: "가람선 · 공사 중",
      detail: "개통 목표 2028년 12월",
      className: "callout",
      draft: false,
    });
  });

  it("수립안(plan_status draft) 구간이면 설명 상자에 수립안 표시를 단다 — 변경 표식과 별개", () => {
    const draftLines = [{ ...TEST_LINES[0], sections: [{ ...TEST_LINES[0].sections[0], plan_status: "draft" as const }] }];
    const draftSections = flattenSections(draftLines);
    const [draftDrawable] = buildDrawables(draftSections, FEATURES, createLayerState({ selectedLineId: "garam" }));
    expect(draftDrawable.draft).toBe(true);
    expect(calloutText(draftDrawable).draft).toBe(true);
    expect(garam.draft).toBe(false);
  });

  it("개통 목표가 없으면 미정", () => {
    const undated = { ...garam, flats: [{ ...garam.flats[0], section: { ...garam.flats[0].section, target_open: null } }] };
    expect(calloutText(undated).detail).toBe("개통 목표 미정");
  });

  it("테두리는 등급 선 모양과 같다 — ② 파선 · ③ 점선", () => {
    expect(calloutText({ ...garam, tier: 2 }).className).toBe("callout plan");
    expect(calloutText({ ...garam, tier: 3 }).className).toBe("callout idea");
    expect(calloutText({ ...garam, tier: 2 }).title).toBe("가람선 · 확정 계획");
  });

  it("공유 선형은 구간 수를 밝힌다", () => {
    const text = calloutText(naru);
    expect(text.title).toBe("나루선 · 공사 중");
    expect(text.detail).toContain("구간 2개");
    expect(text.detail).toContain("구간마다 다름");
  });

  it("공유 선형의 구간 개통 목표가 모두 같으면 그 값을 쓴다", () => {
    const same = { ...naru, flats: naru.flats.map((f) => ({ ...f, section: { ...f.section, target_open: null } })) };
    expect(calloutText(same).detail).toContain("개통 목표 미정");
  });
});

describe("placeCallouts", () => {
  const box = { w: 200, h: 58 };
  const intersects = (a: { x: number; y: number; w: number; h: number }, b: typeof a) =>
    a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

  it("한 노선의 두 구간 가운데가 가까워도 설명 상자끼리 겹치지 않는다", () => {
    // 실측(GTX-B, 1400×1000 캡처): 첫 상자는 오른쪽 위, 둘째 상자는 왼쪽 아래로 놓여 겹쳤다
    const size = { x: 1400, y: 840 };
    const items = [
      { point: { x: 523, y: 385 }, box: { w: 210, h: 58 } },
      { point: { x: 872, y: 266 }, box: { w: 210, h: 58 } },
    ];
    const naive = items.map((it, i) => calloutBox(it.point, it.box, calloutPlacement(it.point, size, it.box, i)));
    expect(intersects(naive[0], naive[1])).toBe(true);
    const placed = placeCallouts(items, size);
    const boxes = placed.map((p, i) => calloutBox(items[i].point, items[i].box, p));
    expect(intersects(boxes[0], boxes[1])).toBe(false);
  });

  it("겹치지 않으면 calloutPlacement 의 차례 규칙을 그대로 따른다", () => {
    const size = { x: 1200, y: 800 };
    const items = [
      { point: { x: 300, y: 200 }, box },
      { point: { x: 900, y: 600 }, box },
    ];
    expect(placeCallouts(items, size)).toEqual([
      calloutPlacement(items[0].point, size, box, 0),
      calloutPlacement(items[1].point, size, box, 1),
    ]);
  });

  it("열린 구간 상세 자리(room)로는 상자를 내지 않는다", () => {
    // 실측(GTX-B, 1400×1000 캡처): 오른쪽 상자가 구간 상세 패널 밑으로 들어갔다
    const size = { x: 1400, y: 840 };
    const items = [{ point: { x: 940, y: 228 }, box: { w: 210, h: 58 } }];
    const [placed] = placeCallouts(items, size, { right: 380, bottom: 0 });
    const b = calloutBox(items[0].point, items[0].box, placed);
    expect(b.x + b.w).toBeLessThanOrEqual(1400 - 380);
  });

  it("좁은 화면에서 열린 판(room.bottom) 위에 상자를 놓는다", () => {
    const size = { x: 400, y: 714 };
    const items = [{ point: { x: 120, y: 150 }, box: { w: 200, h: 58 } }];
    const [placed] = placeCallouts(items, size, { right: 0, bottom: 500 });
    const b = calloutBox(items[0].point, items[0].box, placed);
    expect(b.y + b.h).toBeLessThanOrEqual(714 - 500);
  });

  it("휴대폰 폭에서도 겹치지 않는 자리를 찾는다", () => {
    const size = { x: 400, y: 500 };
    const items = [
      { point: { x: 200, y: 250 }, box },
      { point: { x: 230, y: 240 }, box },
    ];
    const placed = placeCallouts(items, size);
    const boxes = placed.map((p, i) => calloutBox(items[i].point, box, p));
    expect(intersects(boxes[0], boxes[1])).toBe(false);
  });
});

describe("calloutPlacement", () => {
  const box = { w: 180, h: 54 };

  it("넓은 화면: 차례에 따라 오른쪽·왼쪽", () => {
    expect(calloutPlacement({ x: 600, y: 400 }, { x: 1200, y: 800 }, box, 0).direction).toBe("right");
    expect(calloutPlacement({ x: 600, y: 400 }, { x: 1200, y: 800 }, box, 1).direction).toBe("left");
  });

  it("오른쪽에 자리가 없으면 왼쪽으로 뒤집는다", () => {
    const placed = calloutPlacement({ x: 1100, y: 400 }, { x: 1200, y: 800 }, box, 0);
    expect(placed.direction).toBe("left");
    expect(placed.offset[0]).toBeLessThan(0);
  });

  it("왼쪽에 자리가 없으면 오른쪽으로 뒤집는다", () => {
    expect(calloutPlacement({ x: 60, y: 400 }, { x: 1200, y: 800 }, box, 1).direction).toBe("right");
  });

  it("휴대폰 폭에서 어느 쪽으로도 상자가 화면 밖으로 나가지 않는다", () => {
    const size = { x: 360, y: 640 };
    for (const x of [10, 90, 180, 270, 350]) {
      for (const index of [0, 1]) {
        const point = { x, y: 300 };
        const placed = calloutPlacement(point, size, box, index);
        let left: number;
        if (placed.direction === "right") left = x + placed.offset[0];
        else if (placed.direction === "left") left = x + placed.offset[0] - box.w;
        else left = x + placed.offset[0] - box.w / 2;
        expect(left).toBeGreaterThanOrEqual(0);
        expect(left + box.w).toBeLessThanOrEqual(size.x);
      }
    }
  });

  it("좌우 어느 쪽에도 못 놓으면 위·아래로, 위가 모자라면 아래로", () => {
    const size = { x: 360, y: 640 };
    expect(calloutPlacement({ x: 180, y: 300 }, size, box, 0).direction).toBe("top");
    expect(calloutPlacement({ x: 180, y: 70 }, size, box, 0).direction).toBe("bottom");
  });
});

describe("estimateTextWidth", () => {
  it("한글은 글자 크기만큼, 로마자·숫자는 더 좁게", () => {
    expect(estimateTextWidth("가나", 10)).toBe(20);
    expect(estimateTextWidth("ab", 10)).toBeLessThan(20);
  });
});

describe("distanceToLinesM", () => {
  it("선 위의 점은 0, 떨어진 점은 미터 거리", () => {
    const lines: [number, number][][] = [[[37, 131], [37, 131.02]]];
    expect(distanceToLinesM(37, 131.01, lines)).toBeCloseTo(0, 3);
    // 위도 0.001도 ≈ 111 m
    expect(distanceToLinesM(37.001, 131.01, lines)).toBeGreaterThan(105);
    expect(distanceToLinesM(37.001, 131.01, lines)).toBeLessThan(117);
  });
});

describe("resolveStations", () => {
  const drawables = buildDrawables(SECTIONS, FEATURES, createLayerState({ selectedLineId: "garam" }));
  const selected = drawables.filter((d) => d.selected);

  it("고른 노선의 nearby_stations 를 운영 역 좌표와 잇고, 만나는 기존 노선을 센다", () => {
    expect(resolveStations(selected, TEST_DATA.stations.existing)).toEqual([
      { name: "다솔", label: "다솔", undecided: false, lat: 37.0, lon: 131.02, lineNames: ["1호선", "2호선"] },
    ]);
  });

  it("위치 미정 경유지는 노선도 이름 + 「위치 미정」 이름표를 단다 (자리는 임시로 운영 역)", () => {
    const marked = selected.map((d) => ({
      ...d,
      flats: d.flats.map((f) => ({
        ...f,
        section: {
          ...f.section,
          nearby_stations: f.section.nearby_stations.map((n) => ({ ...n, position: "undecided" as const, plan_name: "다솔들" })),
        },
      })),
    }));
    expect(resolveStations(marked, TEST_DATA.stations.existing)).toEqual([
      { name: "다솔", label: "다솔들 · 위치 미정", undecided: true, lat: 37.0, lon: 131.02, lineNames: ["1호선", "2호선"] },
    ]);
  });

  it("같은 이름이 여럿이면 선형에 가장 가까운 역", () => {
    const stations = [
      { name: "다솔", lat: 37.2, lon: 131.02 },
      { name: "다솔", lat: 37.0005, lon: 131.02 },
    ];
    expect(resolveStations(selected, stations)[0].lat).toBe(37.0005);
  });

  it("좌표를 못 찾거나 선형에서 먼 역은 싣지 않는다 — 짐작하지 않는다", () => {
    expect(resolveStations(selected, [])).toEqual([]);
    expect(resolveStations(selected, [{ name: "다솔", lat: 37.5, lon: 131.02 }])).toEqual([]);
  });

  it("같은 역이 여러 구간에 나오면 한 번만, 노선은 합친다", () => {
    const twice = [
      selected[0],
      {
        ...selected[0],
        key: "x",
        flats: [
          {
            ...selected[0].flats[0],
            section: { ...selected[0].flats[0].section, nearby_stations: [{ station: "다솔", lines: ["분당선"] }] },
          },
        ],
      },
    ];
    expect(resolveStations(twice, TEST_DATA.stations.existing)).toEqual([
      { name: "다솔", label: "다솔", undecided: false, lat: 37.0, lon: 131.02, lineNames: ["1호선", "2호선", "수인분당선"] },
    ]);
  });
});

describe("placeStationLabels", () => {
  const size = { x: 1000, y: 700 };
  const st = (name: string, lines: number, x: number, y: number) => ({ name, lineCount: lines, point: { x, y } });

  it("확대 단계가 낮으면 모두 숨긴다", () => {
    const placed = placeStationLabels([st("가", 1, 100, 100)], size, LABEL_MIN_ZOOM - 0.25);
    expect(placed.get("가")).toBeNull();
  });

  it("떨어져 있으면 모두 오른쪽에 붙인다", () => {
    const placed = placeStationLabels([st("가", 1, 100, 100), st("나", 1, 100, 300)], size, 12);
    expect(placed.get("가")).toBe("right");
    expect(placed.get("나")).toBe("right");
  });

  it("겹치면 여러 기존 노선과 만나는 역이 먼저 자리를 잡고, 다른 역은 반대쪽으로", () => {
    const placed = placeStationLabels([st("가나다", 1, 100, 100), st("라마바", 3, 104, 104)], size, 12);
    expect(placed.get("라마바")).toBe("right");
    expect(placed.get("가나다")).toBe("left");
  });

  it("양쪽 다 겹치면 우선순위가 낮은 이름표를 숨긴다", () => {
    const placed = placeStationLabels(
      [st("가나다", 1, 500, 100), st("라마바", 2, 500, 104), st("사아자", 3, 500, 108)],
      size,
      12,
    );
    expect(placed.get("사아자")).toBe("right");
    expect(placed.get("라마바")).toBe("left");
    expect(placed.get("가나다")).toBeNull();
  });

  it("화면 오른쪽 끝에서는 왼쪽으로 뒤집는다", () => {
    expect(placeStationLabels([st("가나다", 1, 990, 100)], size, 12).get("가나다")).toBe("left");
  });

  it("이미 차지한 자리(설명 상자)와 겹치지 않는다", () => {
    const placed = placeStationLabels([st("가나다", 1, 100, 100)], size, 12, [{ x: 105, y: 80, w: 200, h: 50 }]);
    expect(placed.get("가나다")).toBe("left");
  });
});

describe("변경 표식 번짐 선 (F19)", () => {
  it("표식이 없으면 번짐 선을 그리지 않는다", () => {
    expect(haloStyleOf(null, false)).toBeNull();
    expect(haloStyleOf(undefined, true)).toBeNull();
  });

  it("표식 색·굵기로 번짐 선을 만들고, 고른 구간이면 불투명도를 높인다", () => {
    expect(haloStyleOf("new", false)).toEqual({
      color: CHANGE_COLORS.new.halo,
      weight: CHANGE_HALO.weight,
      opacity: CHANGE_HALO.opacity,
    });
    expect(haloStyleOf("changed", true)).toEqual({
      color: CHANGE_COLORS.changed.halo,
      weight: CHANGE_HALO.weight,
      opacity: CHANGE_HALO.selectedOpacity,
    });
  });

  it("buildDrawables 는 구간 표식 가운데 가장 강한 것(NEW)을 싣는다", () => {
    const marked = SECTIONS.map((flat) => {
      if (flat.section.id === "garam-1") return { ...flat, change: "changed" as const };
      if (flat.section.id === "garam-2") return { ...flat, change: "new" as const };
      return flat;
    });
    const garam = buildDrawables(marked, FEATURES, createLayerState()).find((d) => d.key === "garam-1");
    expect(garam?.change).toBe("changed");
  });

  it("개략 선형이면 설명 상자에 「개략」을 밝힌다", () => {
    const text = calloutText({
      lineName: "가람선",
      tier: 1,
      shared: false,
      flats: SECTIONS.slice(0, 1),
      totalSections: 1,
      approx: true,
    });
    expect(text.detail).toContain("개략");
  });
});
