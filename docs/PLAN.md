# PLAN — seoul-rail-progress

| 항목 | 내용 |
|------|------|
| 버전 | v0.3 |
| 작성일 | 2026-11-28 |
| 기준 | SPEC v1.2 |

## 1. 아키텍처

![시스템 구조](images/plan-architecture.png)

*그림 — 수집(손, 월 1회) · 선형 파이프라인(Python) · 웹(정적) 세 층. 빌드 때는 외부 호출이 없다.*

```
[수집 — 손으로 실행, 월 1회]
  codex exec (웹 검색)      → research/web-YYYY-MM-DD.md
  gemini -p (유튜브 검색)   → research/youtube-YYYY-MM-DD.md
        ↓ Claude가 출처 링크를 열어 대조
  data/lines.json (손 관리, 출처·기준일 필수)

[선형 파이프라인 — Python, 로컬 실행]
  Overpass API → pipeline/ (받기 → 정제 → 단순화 → 환승역 대조)
        ↓
  public/data/existing.geojson · new_lines.geojson · stations.json · meta.json   ← 커밋하는 경계 산출물

[웹 — Next.js 정적 export, Vercel]
  public/data/* + data/lines.json → 지도(/) · 도식 노선도(/diagram)
```

빌드는 외부 호출을 하지 않는다. 원본 Overpass 응답은 `data/raw/`에 두고 커밋하지 않는다(재현은 파이프라인 재실행).

## 2. 모듈

| 모듈 | 역할 | 테스트 |
|------|------|--------|
| `pipeline/overpass.py` | Overpass 질의·받기(표준 라이브러리 `urllib`), 재시도 | 응답 stub |
| `pipeline/geometry.py` | way 잇기, 좌표 단순화, 수도권 경계 자르기, **구간 경계 역에서 선형 자르기** | 순수 함수, 테스트 먼저 |
| `pipeline/transfers.py` | 신규 역 ↔ 기존 역 대조(이름 정규화 + 거리 임계) | 순수 함수, 테스트 먼저 |
| `pipeline/approx.py` | OSM에 없는 노선의 개략 선형(경유 역 좌표 잇기) | 순수 함수 |
| `pipeline/export.py` | GeoJSON·JSON 내보내기, 바이트 재현 | 스냅샷 |
| `src/lib/lines.ts` | `lines.json` 스키마 검증(노선 → 구간), 단계 → 등급 계산, 개통 목표 정렬·연도 필터 | Vitest, 테스트 먼저 |
| `src/lib/layers.ts` | 토글 상태(전체·노선별·등급별·개통 연도) 계산 | Vitest, 테스트 먼저 |
| `src/components/RailMap.tsx` | react-leaflet 지도(`ssr: false`) | 컴포넌트 테스트 |
| `src/components/LayerPanel.tsx` | 전체 토글·노선별 체크박스·등급 토글·범례 | 컴포넌트 테스트 |
| `src/components/LineDetail.tsx` | 구간 상세(7단계 표시·출처·영상) + 같은 노선의 구간 비교 | 컴포넌트 테스트 |
| `src/components/OpeningTimeline.tsx` | 개통 일정 표(F15) | 컴포넌트 테스트 |

재사용: `../seoul-subway-analytics/src/components/StationMap.tsx`·`MapExplorer.tsx`의 지도 구성, `../basic_data2/station_coords_canonical.csv`.

## 3. 마일스톤

![마일스톤 순서](images/plan-milestones.png)

*그림 — M0~M6. 마일스톤마다 사용자 확인을 거치고, 화면 구현(M4·M5)은 시안 합의(M3) 뒤에 한다.*

**구상 시안 먼저 (2026-11-28 사용자 요청)**: M0 앞에 HTML 구상 시안(`docs/mockups/concept-ui.html`, 예시 데이터)을 만들어 아이디어가 화면에서 어떻게 보이는지 먼저 확인한다. 워크스페이스 규칙은 Claude Design 캔버스지만 이번에는 사용자가 HTML을 지정했다. 정식 합의(M3)는 실데이터가 나온 뒤 이 시안을 고쳐서 한다.

| M | 내용 | 완료 기준 |
|---|------|-----------|
| M0 | 데이터 실측 — ChatGPT 웹 수집으로 노선·**구간별 개통 목표** 후보 목록(구간별 공식 출처가 얼마나 있는지), OSM 선형 확보율(기존·공사·계획), Gemini 유튜브 수집 시험 1회 | 노선 목록 표와 확보율을 `docs/MEASURE.md`에 기록, 필요하면 SPEC 조정 |
| M1 | 선형 파이프라인 + 환승역 대조 | ruff·mypy·pytest 통과, 산출물 바이트 재현 |
| M2 | `lines.json` 작성(구간 단위, 출처 대조) + 스키마 검증 + 영상 링크 | 빌드 때 검증 통과, 전 항목 출처·기준일 있음 |
| M3 | 디자인 시안(Claude Design 캔버스) — 지도·패널·상세·모바일 | 사용자 합의 → `DESIGN.md` |
| M4 | 실제 지도 화면 (F1~F9·F11~F15) | lint·Vitest·build 통과, 화면 확인 |
| M5 | 도식 노선도 (F10) | 시안 합의 뒤 구현, 같은 검증 |
| M6 | 보안 점검 → README 2종 → 깃허브·Vercel 배포 | 배포 전 점검 4항목 |

각 마일스톤 끝에 사용자 확인 뒤 다음으로 넘어간다.

## 4. 테스트 전략

- 로직 모듈은 테스트 먼저(Red → Green → Refactor). Overpass·LLM 호출은 stub.
- 데이터 계약: `lines.json` 스키마(구간마다 출처·기준일·단계 1~7), GeoJSON의 구간 id가 `lines.json`과 1:1.
- 수집 단계(codex·gemini)는 테스트 대상이 아니다 — 산출물은 단서이고, 계약은 `lines.json`에서 검사한다.

## 5. 의존성

- 웹: next, react, leaflet, react-leaflet, tailwindcss, vitest, testing-library (seoul-subway-analytics와 같은 구성)
- Python: 런타임 의존성 없음(표준 라이브러리). dev: ruff, mypy, pytest
- 전역 도구: Codex CLI(있음), Gemini CLI 0.71.1(2026-11-28 설치)

## 6. 리스크

| 리스크 | 대응 |
|--------|------|
| 구간별 개통 목표가 공식 자료에 없다 | "미정"으로 표시, 추정 금지. M0에서 확보율 측정 |
| OSM 선형이 구간 경계와 맞지 않는다 | 경계 역 좌표에서 자른다(geometry), 테스트로 고정 |
| OSM에 ②·③ 선형이 적다 | M0에서 확보율 측정, 개략 선형(F8)으로 보완 |
| LLM 수집 결과의 오류·낡은 정보 | 출처 링크를 직접 열어 대조한 값만 싣는다 |
| 영상 링크가 죽는다 | 월 1회 갱신 때 링크 점검 |
| Overpass 응답이 크다·느리다 | 노선 종류별로 나눠 받기, 원본 캐시 |
| 도식 노선도 좌표 수작업 | M5로 분리, M4 배포 뒤 범위 재확인 |
