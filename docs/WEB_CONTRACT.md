# WEB_CONTRACT — 웹 공유 계약 (M4)

| 항목 | 내용 |
|------|------|
| 작성일 | 2026-11-28 |
| 기준 | SPEC v1.5 · DESIGN v0.1 · 시안 `docs/mockups/concept-ui-preview.html` |
| 범위 | T4-1(뼈대)·T4-2(로직)에서 고정한 타입·상태·컴포넌트 props·파일 소유. 선형 파이프라인 계약은 `docs/CONTRACT.md` |

세 레인이 동시에 컴포넌트를 구현한다. **이 문서와 §6의 공유 파일은 레인이 혼자 고치지 않는다.**
계약이 모자라면 고치지 말고 보고에 적는다(무엇이 왜 필요한지).

## 1. 뼈대

| 항목 | 내용 |
|------|------|
| 스택 | Next.js 16.4.6 · React 19.2.4 · TypeScript strict · Tailwind 4 · leaflet 1.9 · react-leaflet 5 · Vitest 4 · Testing Library · ESLint 9 — `eslint-config-next` 도 16.4.6. 보안 점검(npm audit)으로 next 를 16.2.10 에서 올렸다(2026-11-28, 취약점 0). **이 목록 밖의 패키지는 넣지 않는다** |
| 내보내기 | 정적 export (`next.config.ts`의 `output: "export"`) → `out/` |
| 명령 | `npm run dev` · `npm run lint` · `npm test` · `npm run build` — 반드시 프로젝트 루트에서 |
| 경로 별칭 | `@/*` → `src/*` |
| 테스트 위치 | `src/**/*.test.ts(x)` (파이썬 테스트는 `tests/`). 환경 jsdom, `globals` 꺼짐 — `describe`·`it`·`expect`·`vi`는 `vitest`에서 가져온다 |
| 데이터 | `src/app/page.tsx`(서버)가 빌드 때 `loadAppData()`로 `public/data/*` 다섯 파일을 읽어 `RailApp`에 props로 넘긴다. 화면에서 fetch 하지 않는다. `lines.json`은 `parseLinesDoc`으로 검사하고 어긋나면 빌드가 멈춘다(N2) |
| 상태 | `RailApp`의 `useReducer(layersReducer)` 하나. 컴포넌트는 `state`·`dispatch`를 받는다 |
| 지도 | `RailMap`은 `RailApp`이 `next/dynamic` `ssr: false`로만 불러온다 |

화면 배치(`RailApp`, DESIGN §2):

```
<main>
  .stage                      지도 영역 (높이 clamp(560px, 84vh, 920px))
    RailMap                   .stage-map — 영역 전체
    .over.slot-title          제목 + 고른 노선 이름        (RailApp)
    .over.slot-attr           OSM 출처 · 데이터 기준일      (RailApp, F9)
    .over.slot-panel          LayerPanel                  왼쪽 위
    .over.slot-detail         SectionDetail               오른쪽 위 · 720px 이하는 아래에서 올라오는 판
    .over.slot-picker         LinePicker                  아래쪽 버튼 줄
  .below                      지도 아래
    OpeningTimeline
    출처 표기(좁은 화면용)     (RailApp)
```

자리(`.slot-*`)의 위치는 `RailApp`·`globals.css`가 정하고, 컴포넌트는 자리 안의 내용과 자기 겉모양(바탕·테두리·폭)을 그린다.

## 2. 타입 (`src/lib/types.ts`)

데이터 파일을 실제로 열어 확인한 구조다 (2026-11-28: 노선 57 · 구간 73 · 선형 feature 18 · 기존 노선 21 + 강 3 · 운영 역 736 · OSM 신규 역 56).

| 타입 | 내용 |
|------|------|
| `Stage` | `1 \| 2 \| … \| 7` |
| `Tier` | `1 \| 2 \| 3` — 1 공사 중 · 2 확정 계획 · 3 구상 |
| `TierOrOpen` | `Tier \| "open"` — `tierOf`의 결과 |
| `GeometryKind` | `"osm" \| "osm-partial" \| "osm-line" \| "point" \| "approx" \| "none"` (지금 데이터: osm 16 · osm-partial 4 · osm-line 2 · point 2 · none 49 · approx 0). `osm-partial` = 선형이 구간의 일부만 있음(선은 그대로 그리고 "선형 일부만 있습니다"), `point` = 역 하나짜리 구간(선 대신 역 표식) |
| `Source` | `{ title, url }` — 구간마다 1~5개 |
| `Video` | `{ title, channel, url, published }` — 지금은 전 노선이 빈 배열 |
| `NearbyStation` | `{ station, lines[] }` — **확정 환승역이 아니라 선형 150 m 안의 운영 역 후보.** `lines`는 CSV 표기(예: "경부선") → `existingLineNameOf`로 바꾼다 |
| `Section` | `id · from · to · kind · stage · target_open("YYYY" \| "YYYY-MM" \| null) · sources[] · as_of("YYYY-MM-DD" \| "YYYY-MM") · geometry_kind · osm_name?(none 구간에는 키 없음) · nearby_stations[] · transfers?(지금 데이터에 없음) · research_row` |
| `Line` | `{ id, name, videos[], sections[] }` |
| `LinesDoc` | `{ as_of, note, lines[] }` — `lines.json` |
| `FlatSection` | `{ lineId, lineName, section, tier }` — 노선 정보를 붙여 펼친 구간. 지도·목록·일정 표의 공통 단위 |
| `LonLat` | `[경도, 위도]` — **Leaflet은 `[위도, 경도]`이므로 뒤집어 쓴다** |
| `SectionFeatureProps` | `{ geometry_kind: "osm" \| "osm-partial" \| "approx", line_id, section_id }` · `{ geometry_kind: "osm-line", line_id, section_id: null, section_ids[] }` · `{ geometry_kind: "point", line_id, section_id }` |
| `SectionFeatureCollection` | `sections.geojson` — feature 는 `MultiLineString`(osm·osm-partial·osm-line) 또는 `Point`(point). 점은 `geometry.type` 으로 구분한다 (feature 23개) |
| `ExistingFeatureProps` | `{ kind: "line" \| "river", name }` |
| `ExistingFeatureCollection` | `existing.geojson` |
| `ExistingStation` · `NewStation` · `StationsDoc` | `stations.json` — `{ existing[], new[] }`. `NewStation.osm_kind`·`osm_opening_date`는 OSM 커뮤니티 표기라 **등급·개통 목표로 화면에 쓰지 않는다** |
| `Meta` | `meta.json` — `as_of`, `osm.attribution`, `osm.copyright_url` 등 |
| `AppData` | `{ lines, sectionFeatures, existing, stations, meta }` |

`public/data/new_osm.geojson`(OSM 묶음 원본)은 화면이 읽지 않는다.

## 3. 로직

### 3.1 `src/lib/lines.ts`

| 함수·상수 | 규칙 |
|-----------|------|
| `STAGES` · `STAGE_NAMES` · `stageName(stage)` | 1 계획 반영 · 2 예타 · 3 기본계획 고시 · 4 설계 · 5 착공·공사 · 6 시운전 · 7 개통 |
| `tierOf(stage)` | 5·6 → 1 · 3·4 → 2 · 1·2 → 3 · 7 → `"open"` |
| `tierName(tier)` | 공사 중 · 확정 계획 · 구상 · 개통 |
| `flattenSections(lines)` | 노선 순서·구간 순서를 지켜 `FlatSection[]` |
| `parseTargetOpen(v)` · `targetYear(v)` | `"2028"` → `{year: 2028, month: null}`, `"2028-07"` → `{2028, 7}`, null·다른 꼴 → null |
| `compareTargetOpen(a, b)` | 이른 것이 앞. **같은 해에서는 월이 적힌 것이 연도만 적힌 것보다 앞**(연도만 = 그 해 끝으로 본다). 미정은 맨 뒤 |
| `sortByTargetOpen(sections)` | 새 배열. 같은 값끼리는 원래 순서 |
| `sectionsOfLine(line)` | 한 노선의 구간을 개통 목표 순으로 (F7) |
| `passesYear(targetOpen, yearMax, includeUndated)` | 개통 목표가 있으면 `yearMax === null` 이거나 연도 ≤ `yearMax`. **미정은 `includeUndated`일 때만 통과하고 상한과 무관** |
| `filterByYear(sections, yearMax, includeUndated)` | 위 판정으로 거른다 |
| `yearRange(sections)` | `{ min, max }` 또는 null — 연도 슬라이더 범위 (지금 데이터 2026~2033) |
| `formatTargetOpen(v)` | `"2028"` → `2028` · `"2028-12"` → `2028년 12월` · null → `미정` |
| `formatAsOf(v)` | `"2026-07-21"` → `2026년 7월 21일` · `"2026-09"` → `2026년 9월` |
| `hasGeometry(section)` | `geometry_kind !== "none"` |
| `sectionIdsOfFeature(props)` | feature가 그리는 구간 id들 (osm-line은 여러 개) |
| `parseLinesDoc(raw)` | 화면이 기대는 필드를 검사하고 어긋나면 오류: 단계 1~7, 개통 목표 꼴, 출처 1개 이상(http/https), 기준일, geometry_kind, id 중복, **공정률을 뜻하는 키(progress·percent·pct·rate·공정)가 있으면 오류** |

### 3.2 `src/lib/layers.ts`

상태 `LayerState`:

| 필드 | 타입 | 처음 값 | 뜻 |
|------|------|---------|----|
| `existingOff` | `string[]` | `[]` | 꺼 둔 기존 노선 이름. 비어 있으면 전부 켜짐 |
| `tiers` | `Record<Tier, boolean>` | 셋 다 `true` | 등급별 표시 (F5) |
| `yearMax` | `number \| null` | `null` | 개통 연도 상한. null = 제한 없음 (F14) |
| `includeUndated` | `boolean` | `true` | 미정 포함 |
| `selectedLineId` | `string \| null` | `null` (`RailApp`은 `sinansan`이 있으면 그것으로 시작 — 시안과 같다) | 고른 노선 |
| `selectedSectionId` | `string \| null` | `null` | 고른 구간 — 있으면 구간 상세가 열린다 |

액션 `LayerAction`:

| 액션 | 값 | 결과 | 쓰는 곳 |
|------|----|------|---------|
| `existing/toggle` | `name` | 그 노선을 켜고 끈다 | LayerPanel (F4) |
| `existing/set` | `name`, `on` | 그 노선을 정한 값으로(여러 번 보내도 같다) | 환승역에서 노선 켜기 (F6) |
| `existing/setAll` | `names`, `on` | 전부 켜거나(`existingOff = []`) 전부 끈다(`= names`) | LayerPanel 전체 토글 (F3) |
| `tier/toggle` | `tier` | 그 등급만 뒤집는다 | LayerPanel (F5) |
| `year/setMax` | `year \| null` | 연도 상한 | LayerPanel (F14) |
| `undated/set` | `on` | 미정 포함 여부 | LayerPanel (F14) |
| `line/select` | `lineId \| null` | 노선을 고르고 **고른 구간은 비운다** | LinePicker · 지도 |
| `section/select` | `lineId`, `sectionId` | 구간과 그 노선을 함께 고른다 | 지도 · 일정 표 · 상세의 다른 구간 |
| `section/clear` | — | 구간만 비운다(노선은 남는다) | 상세 닫기 |

판정 함수:

| 함수 | 규칙 |
|------|------|
| `createLayerState(overrides?)` | 처음 상태 |
| `layersReducer(state, action)` | 상태를 고쳐 쓰지 않는다 |
| `isExistingVisible(state, name)` | `existingOff`에 없으면 참 |
| `existingAllState(state, names)` | `"all" \| "some" \| "none"` — 전체 체크박스(some이면 indeterminate) |
| `isSectionVisible(state, flat)` | **등급이 켜져 있고 연도 필터를 통과하면 참.** 고른 노선·구간인지는 보지 않는다. 7단계(개통)는 거짓 |
| `hasGeometry(section)` | `none` 만 거짓. `osm-partial`·`point` 도 참 |
| `visibleSections(state, sections)` | 위 판정으로 거른다 |

보이는지에 관한 약속:

- 지도는 `hasGeometry` 이고 `isSectionVisible` 인 구간만 그린다. `none` 구간은 지도에 없고 목록·일정 표에만 있다(SPEC v1.5).
- 공유 선형(osm-line) feature는 그 구간들 가운데 하나라도 보이면 그린다. 등급 모양은 보이는 구간 가운데 가장 앞선 등급을 따르고, 누르면 `line/select`(구간을 가릴 수 없으므로).
- 노선 고르기와 일정 표는 **전부 싣고**(F15 "전 구간"), 걸러진 것은 "걸러짐" 표시를 단다 — 숨기지 않는다. 고른 노선이 걸러져도 글자는 흐리게 하지 않는다.
- 역 하나짜리 구간(`point`)은 지도에 역 표식(등급 모양 고리 + 이름표)으로 그리고, 누르면 그 구간을 고른다. 선형 일부(`osm-partial`)는 등급 선 모양 그대로 그린다.
- 가까운 기존 역 표식(흰 점·고리)은 누를 수 있다(키보드 Enter 포함): 만나는 기존 노선 이름을 작은 상자로 보여 주고 그 노선들을 켠다. 상자 글은 "만나는 노선 …"이며 "환승역"이라고 쓰지 않는다.
- 노선 고르기로 노선을 고르면 그 노선의 첫 구간(개통 목표 순)을 함께 고른다 — 선형이 없는 노선도 상세가 열린다.
- 걸러진 구간을 골라도 필터를 자동으로 풀지 않는다.

### 3.3 `src/lib/colors.ts`

| 이름 | 내용 |
|------|------|
| `COLORS` | DESIGN §3 · 시안 색: `bg #0A0C10` · `map #0E1116` · `river #152238` · `ink #F4F1E8` · `muted #969DAB` · `rule #2A303B` · `amber #F5A524` · `amberPale #FFDFA0` · `warn #FF8A65` · `casing #0E1116` · `onAmber #17130A` · `stationDot #FFFFFF` |
| `EXISTING_LINE_COLORS` · `existingLineColor(name)` | `existing.geojson`의 노선 이름 → 노선색 (`build_concept_data.py`의 EXISTING 표). 표에 없으면 `#56617A` |
| `OTHER_RAIL_NAME` | `"기타 철도"` |
| `existingLineNameOf(csvName)` | `nearby_stations[].lines` 표기 → 기존 노선 이름. 모르면 null(짐작하지 않는다). 지금 데이터의 19개 표기는 모두 바뀐다(테스트) |
| `TIER_STYLE[tier]` | `{ color, dashArray, opacity }` — ① 주황 실선 · ② 연한 주황 파선 `"8 7"` · ③ 연한 주황 점선 `"2 7"`, 불투명도 0.7. **점선 간격과 0.7은 시안에 없어 뼈대에서 정한 값**(화면 확인 때 조정) |
| `LINE_STYLE` | 고른 노선 굵기 7(테두리 12) · 나머지 2.5(테두리 5)·불투명도 0.5 · 기존 노선 1.6 / 0.5 · 기타 철도 1 / 0.35 · 강 12 |

Leaflet은 색을 속성에 직접 써넣어 CSS 변수가 해석되지 않는다 — 지도는 `colors.ts` 상수를, 나머지는 CSS 토큰을 쓴다.

### 3.4 그 밖

| 파일 | 내용 |
|------|------|
| `src/lib/data.ts` | `loadAppData(): AppData` — `node:fs`를 쓰므로 **서버(빌드)·테스트에서만**. 클라이언트 컴포넌트에서 가져오지 않는다 |
| `src/lib/testdata.ts` | `makeSection(id, stage, targetOpen, extra?)` · `TEST_LINES`(가상 노선 3 · 구간 6) · `TEST_DATA: AppData` — 컴포넌트 테스트 공용. 실제 노선이 아니다 |

## 4. 컴포넌트 props (`src/components/props.ts`)

모든 컴포넌트는 `"use client"`, `export default`, `state: LayerState`와 `dispatch: LayerDispatch`(= `Dispatch<LayerAction>`)를 받는다. 상태를 따로 들지 않는다(접힘·펼침 같은 그 컴포넌트 안의 화면 상태만 예외).

| 컴포넌트 | props | 맡는 요구사항 |
|----------|-------|---------------|
| `RailMap` | `sections: FlatSection[]`(전 구간) · `sectionFeatures` · `existing` · `stations` · `state` · `dispatch` | F1 기존 노선(노선색·캔버스 렌더)·강 · F2 등급별 선 모양 · F13 구간 연도 표식·설명 상자 · 역 이름표 · F6 환승역 고리 표식 · 구간 누르면 `section/select` |
| `LayerPanel` | `existingLines: ExistingLineInfo[]`(`{name, color}`) · `yearRange` · `sections` · `state` · `dispatch` | F2 범례 3줄 · F3 · F4 · F5 · F14(연도 슬라이더 + 미정 포함) · F8 범례의 "개략" · 접기(좁은 화면은 접힌 채 시작) |
| `LinePicker` | `lines: Line[]` · `sections` · `state` · `dispatch` | 신규 노선 버튼 줄(가로 스크롤) · 누르면 `line/select` · 고른 버튼 `aria-pressed` |
| `SectionDetail` | `line: Line \| null` · `sectionId: string \| null` · `state` · `dispatch` | F7 · F8 · F11 영상 · F12 7단계 · 같은 노선의 다른 구간(`sectionsOfLine`, 누르면 `section/select`) · 가까운 기존 역과 그 노선 켜기(`existing/set`) · 닫기(`section/clear`). `sectionId`가 null이면 **아무것도 그리지 않는다** |
| `OpeningTimeline` | `sections: FlatSection[]`(정렬 전) · `state` · `dispatch` | F15 — `sortByTargetOpen`, 줄을 누르면 `section/select` |

`RailApp`(`{ data: AppData }`)이 하는 일: 상태, 제목, 출처·기준일 표기(F9), 자리 배치.

자리표시 구현이 이미 쓰는 접근성 이름 — `RailApp.test.tsx`가 여기에 기댄다. 바꾸지 않는다:

| 컴포넌트 | 역할·이름 |
|----------|-----------|
| `RailMap` | `role="application"` `aria-label="수도권 철도 지도"` |
| `LayerPanel` | `aria-label="표시 설정"` |
| `LinePicker` | `<nav aria-label="신규 노선 고르기">`, 노선마다 이름이 노선 이름인 `<button>` |
| `SectionDetail` | `<aside aria-label="구간 상세">`, 이름이 "닫기"인 `<button>`, 본문에 `등급 이름 · 단계 이름 · 개통 목표 …` |
| `OpeningTimeline` | `<section aria-label="개통 일정">`, 구간마다 누를 수 있는 줄(`button` 역할, 이름에 구간의 시점이 들어간다) |

## 5. 스타일

| 항목 | 내용 |
|------|------|
| 토큰 | `globals.css` `:root` — `--bg --map --card --raised --hover --ink --muted --rule --amber --amber-pale --on-amber --river --warn --sans --mono --edge-left --edge-right` |
| Tailwind | `bg-card` · `bg-raised` · `bg-hover` · `text-ink` · `text-muted` · `border-rule` · `text-amber` · `bg-amber` · `text-amber-pale` · `text-on-amber` · `text-warn` · `font-sans` · `font-mono` |
| 글꼴 | `layout.tsx` — `next/font/google`의 IBM Plex Sans KR(400·500·600·700) · IBM Plex Mono(500·600) |
| 공용 클래스 | `.tier-tag[data-tier="1\|2\|3"]`(등급 꼬리표 — 실선·파선·점선 테두리) · `.year`(고정폭 연도) · `.visually-hidden` |
| Leaflet 툴팁 클래스 | `.pill`(역 이름표, `.new`는 연한 주황) · `.callout`(구간 설명 상자, `.plan` 파선 · `.idea` 점선) · `.year-mark`(구간 가운데 연도 표식) |
| 레인의 스타일 | Tailwind 클래스나 자기 컴포넌트의 CSS 모듈(`RailMap.module.css` 등). `globals.css`는 고치지 않는다 |

## 6. 파일 소유

| 레인 | 파일 | 과제 |
|------|------|------|
| A — 지도 | `src/components/RailMap.tsx` · `RailMap.test.tsx` · `RailMap.module.css` · `src/components/map/**`(나눌 때) | T4-3 · T4-6(표식) |
| B — 설정·고르기 | `src/components/LayerPanel.tsx` · `LayerPanel.test.tsx` · `LayerPanel.module.css` · `LinePicker.tsx` · `LinePicker.test.tsx` · `LinePicker.module.css` | T4-4 |
| C — 상세·일정 | `src/components/SectionDetail.tsx` · `SectionDetail.test.tsx` · `SectionDetail.module.css` · `OpeningTimeline.tsx` · `OpeningTimeline.test.tsx` · `OpeningTimeline.module.css` | T4-5 · T4-6(노선 켜기) · T4-7 |
| 공유 — 혼자 고치지 않는다 | `src/lib/**` · `src/components/props.ts` · `src/components/RailApp.tsx` · `RailApp.test.tsx` · `src/app/**` · 루트 설정 파일 · `package.json` · 이 문서 | 통합 단계 |

레인에 로직이 더 필요하면 자기 컴포넌트 파일(또는 레인 A의 `map/`) 안에 두고, 여러 레인이 쓸 만한 것은 보고에 적어 통합 단계에서 `src/lib`로 옮긴다.

## 7. 데이터에서 알아 둘 것

- 73구간 가운데 **54구간이 선형 없음(none)**, 52구간이 개통 목표 미정이다. 지도에 그려지는 것은 19구간(feature 18개)뿐이므로 목록·일정 표가 지도만큼 중요하다.
- 역 하나짜리 구간(`gtx-a-2` 삼성역 · `gtx-a-3` 창릉역)은 none이다. 역 표식으로 그릴지는 정해지지 않았다 — 그리지 않는다.
- `stations.json`의 `new`(56개)는 어느 노선·구간의 역인지 정보가 없다(이름·좌표뿐). 고른 노선의 역 이름표를 붙이려면 선형과의 거리로 가려야 한다 — 레인 A가 정하고 기준 거리를 보고에 적는다.
- `nearby_stations`는 운영 역 이름만 있다. 좌표는 `stations.existing`에서 이름으로 찾는다(같은 이름이 여럿일 수 있다 — 선형에 가장 가까운 것).
- `transfers`(확정 환승역)는 데이터에 없다. F6은 지금 `nearby_stations`로 "가까운 기존 역"까지만 보일 수 있고, **"환승역"이라고 적지 않는다.**
- `videos`는 전부 비어 있다(T2-5 전). 영상이 없으면 그 칸을 그리지 않는다.
- 공정률(%) 숫자는 어디에도 싣지 않는다. OSM의 `osm_opening_date`는 공식 값이 아니므로 화면에 개통 목표로 쓰지 않는다.

## 7a. 화면 수정 기록 (2026-11-28)

| 항목 | 내용 |
|------|------|
| 보안 | `npm audit` 3건(critical 1 · high 2, next·postcss·sharp) → next · eslint-config-next 16.4.6 으로 올려 0건 |
| 점 · 선형 일부 | `point` · `osm-partial` 을 타입·로직·지도·상세에 반영 (§2·§3.2·§7) |
| 표식 | 가까운 기존 역 표식 누르기(키보드 포함) · 역 하나짜리 구간 표식 |
| 고르기 | 노선 고르기 → 첫 구간 상세 · 걸러진 고른 노선 글자 흐리게 하지 않음 · "걸러짐" 표시 |
| 자리 | 제목·출처 바탕 불투명 · 확대·축소 버튼을 노선 줄 위로 · 상세 열림 시 fitBounds 오른쪽 여백(좁은 화면은 아래 판 높이) |
| 표시 설정 | 좁은 화면 접힘은 CSS 가 정한다 — 펼쳐졌다 접히는 깜빡임 없음 |
| 아이콘 | `src/app/icon.svg` — 어두운 바탕(`#0A0C10`) 주황 원(`#F5A524`) |

## 8. 검증

```bash
npm run lint && npm test && npm run build
```

`src/lib/data.test.ts`가 실제 `public/data`를 읽어 계약을 본다: 선형 있는 구간 ↔ feature 1:1, `line_id`·`geometry_kind` 일치, 기존 노선 색, `nearby_stations` 노선 이름 변환, 역 좌표 범위, 기준일·OSM 표기.
