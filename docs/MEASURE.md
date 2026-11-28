# MEASURE — M0 데이터 실측

기준일 2026-11-28. 원본: Overpass 응답 `data/raw/overpass-2026-11-28.json`(커밋 안 함), 질의 `data/raw/q.txt`.

## 1. OSM 선형 확보

범위: 위도 37.0~37.95, 경도 126.45~127.45.

| 항목 | 수 |
|------|----|
| 운영 선로 way (rail·subway·light_rail, service 제외) | 3,177 |
| 역 node (station·halt) | 736 |
| 공사 중 way (`railway=construction`) | 101 |
| 계획 way (`railway=proposed`) | 33 |
| 이름으로 묶은 신규 노선 | 28 |
| 구간(노선 × 태그 × 개통 표기) | 34 — 공사 21 · 계획 13 |
| `opening_date` 표기가 있는 구간 | 22 |

- OSM에는 공사·계획 선형이 꽤 들어 있어 실제 지도는 OSM만으로 그릴 수 있다.
- `opening_date`는 커뮤니티 표기다. 이미 지난 연도(2025)가 공사 중 태그에 남아 있는 구간이 있어 그대로 쓸 수 없다 — 단서로만 쓴다.
- OSM은 "확정 계획"과 "구상"을 구분하지 않는다(둘 다 proposed이거나 아예 없음). 등급은 공식 자료로 정한다.
- 신규 역 node는 거의 없다(공사·계획 역 2개). 신규 역 위치는 따로 구해야 한다.
- 이름 없는 way, 차량기지선(병점기지선)은 뺐다.

### 구간 목록 (OSM 기준, 공식 확인 전)

| 노선 | OSM 태그 | OSM 개통 표기 | 선형 180m 안의 역 수 |
|------|----------|---------------|----------------------|
| 1호선 동탄 연장 | 공사(construction) | 2029 | 0 |
| 7호선 연장 | 공사(construction) | 2027 | 1 |
| 8호선 의정부 연장 | 계획(proposed) | — | 2 |
| 9호선 연장 | 공사(construction) | 2028 | 4 |
| GTX-A | 공사(construction) | 2025 | 4 |
| GTX-B | 공사(construction) | 2030 | 34 |
| GTX-C | 공사(construction) | 2028 | 24 |
| GTX-C | 계획(proposed) | 2030 | 24 |
| 강동하남남양주선 | 계획(proposed) | — | 1 |
| 경강선 연장 | 공사(construction) | 2026 | 11 |
| 대장홍대선 | 공사(construction) | 2030 | 4 |
| 도봉산옥정선 | 공사(construction) | 2026 | 5 |
| 도봉산옥정선 | 공사(construction) | — | 5 |
| 동북선 | 공사(construction) | 2025 | 17 |
| 동북선 | 공사(construction) | 2027 | 17 |
| 동탄인덕원선 | 공사(construction) | 2028 | 17 |
| 동탄트램 1호선 | 계획(proposed) | — | 1 |
| 동탄트램 2호선 | 계획(proposed) | — | 0 |
| 동탄트램 3호선 | 계획(proposed) | — | 1 |
| 별내선 연장 | 계획(proposed) | — | 1 |
| 서해선 연장 | 공사(construction) | — | 0 |
| 서해선-경부고속선 연결선 | 계획(proposed) | 2030 | 0 |
| 송파하남선 | 계획(proposed) | 2028 | 1 |
| 수색-광명 고속철도 | 계획(proposed) | — | 8 |
| 시흥연결선 | 계획(proposed) | — | 0 |
| 신분당선 연장 | 공사(construction) | 2029 | 9 |
| 신분당선 연장 | 계획(proposed) | — | 9 |
| 신안산선 | 공사(construction) | 2026 | 11 |
| 신안산선 | 계획(proposed) | — | 11 |
| 옥정포천선 | 공사(construction) | 2030 | 0 |
| 위례선 | 공사(construction) | 2026 | 2 |
| 평택고속연결선 | 공사(construction) | 2025 | 1 |
| 평택고속연결선 | 공사(construction) | 2026 | 1 |
| 화성고속연결선 | 공사(construction) | 2026 | 1 |

## 2. 공공 API

`research/web-2026-11-28-public-apis.md` — 구간별 단계·개통 목표를 정규 필드로 주는 공개 API는 없다. 사업 단위 목록은 공공데이터포털 2종, 구간별 값은 시행기관 웹·PDF.

## 3. 구간별 단계·개통 목표 (ChatGPT 웹 수집)

`research/web-2026-11-28-lines-sections.md` — 노선 58개, 구간 75개, 공식 개통 목표가 있다고 본 구간 23개(ChatGPT 보고 기준). 출처 직접 대조 결과(`research/verify-part-*.json`): 75행 중 **74 확인**, 1 미확인(신안산선 여의도~서울역). 단서와 달라진 행 27(그중 단계가 바뀐 행 8). **개통 목표가 공식 문서에 명시된 구간 22 / 74(30%)** — 나머지 52는 "미정". 등급: 공사 중 26 · 확정 계획 9 · 구상 39. OSM 선형과 이름이 이어지는 구간 26, 없는 구간 48(대부분 구상 단계).

## 4. 유튜브 수집 (Gemini)

- Gemini CLI + API 키: 일반 응답은 된다(프로젝트 `.gemini/settings.json`으로 API 키 방식 지정).
- **검색 기능(google_search)은 무료 키에서 429(한도 초과)** — `gemini-3.8-flash` 직접 호출로 확인. CLI의 웹 검색 도구도 같은 오류로 재시도만 반복했다.
- **결정(2026-11-28)**: 검색은 YouTube Data API, 선별은 Gemini(검색 없이 목록 안에서만). 신안산선 시험 — 검색어 2개(2025-12 이후) 결과 27개 → 선별 8개, 목록 밖 id 0개. 결과: `research/youtube-2026-11-28-trial-sinansan.md`.
- 영상 제목에 공정률·개통 시점 주장이 많다(예: "2028년 개통"). 이는 영상의 주장이며 단계·개통 목표의 근거로 쓰지 않는다.
