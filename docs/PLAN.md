# PLAN — seoul-rail-progress

| 항목 | 내용 |
|------|------|
| 버전 | v0.6 |
| 작성일 | 2026-11-28 |
| 기준 | SPEC v2.6 |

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
| M7 | 자동 갱신 (F16·N6) — 소식 데이터(`data/news.json`)·검사, 매일 수집 스크립트, 월 단서 스크립트, launchd 등록, 구간 상세 "최근 소식" | pytest·vitest·build 통과, 손 실행 1회 성공, 예약 실행 1회 확인 |
| M8 | 5차 국가철도망 수립안 반영 (SPEC §1.3 · F17~F20) — 원문 확인, `lines.json` 새 구간(수립안 표시) · `data/changes.json`, 개략 선형 · 도식 자리, 변경 띠 · 목록 · 표식 · 이전→이후 비교 | 시안 합의 뒤 화면 구현, `verify.sh` 전 단계 통과, Opus 검증 1회, 배포 화면 확인 |

각 마일스톤 끝에 사용자 확인 뒤 다음으로 넘어간다.

## 4. 테스트 전략

- 로직 모듈은 테스트 먼저(Red → Green → Refactor). Overpass·LLM 호출은 stub.
- 데이터 계약: `lines.json` 스키마(구간마다 출처·기준일·단계 1~7), GeoJSON의 구간 id가 `lines.json`과 1:1.
- 수집 단계(codex·gemini)는 테스트 대상이 아니다 — 산출물은 단서이고, 계약은 `lines.json`에서 검사한다.

## 5. 의존성

- 웹: next, react, leaflet, react-leaflet, tailwindcss, vitest, testing-library (seoul-subway-analytics와 같은 구성)
- Python: 런타임 의존성 없음(표준 라이브러리). dev: ruff, mypy, pytest
- 전역 도구: Codex CLI(있음), Gemini CLI 0.71.1(2026-11-28 설치), ego lite 브라우저(`ego-browser` 스킬)

## 5.1 ego lite 브라우저 활용 (SPEC §5.1 B1~B5)

| 쓰임 | 마일스톤 | 방식 |
|------|----------|------|
| B1 출처 대조 | M2 (T2-6) · 월 1회 갱신 | 대상 목록(미확인 구간·근거가 엇갈린 구간·열리지 않던 출처)을 주 세션이 정하고, 브라우저로 연 내용을 `research/browser-YYYY-MM-DD.md`에 문장·URL·열람일로 남긴 뒤 `research/verify-part-*.json`을 고쳐 `build_lines` 재실행 |
| B2 유튜브 검색·선별 | M7 (T7-9, 매일 갱신) | §5.3 |
| B3 화면 검증 | M4 (T4-15) · M5 | `npm run dev` 또는 `out/`을 띄워 조작. 스크립트 캡처(`scripts/verify.sh` 뒤)의 보완이지 대체가 아니다 |
| B4 로그인 필요한 데이터 | 필요할 때 | 사용자 계정으로 로그인된 상태에서만, 값은 `.env.local`로 |
| B5 배포 | M6 (T6-4·T6-5) | 저장소 생성·Vercel 설정. 조작 전 사용자 확인 |

모델 원칙과의 관계: 브라우저 조작은 주 세션(Fable)이 대상·판정 기준을 정하고, 반복 열람은 Haiku, 판정이 갈리는 대조는 Opus가 본다.

## 5.2 자동 갱신 (M7, SPEC N6)

```
launchd (매일 09:00, 이 맥)                      launchd (매월 1일 09:30)
  └ scripts/daily_update.sh                        └ scripts/monthly_leads.sh
      git pull                                         ChatGPT 웹 검색: 구간별 변화 단서
      유튜브 검색 → Gemini 웹 앱 선별(둘 다 ego lite) → 실재 확인       → research/monthly-YYYY-MM-leads.md
      ChatGPT 웹 검색(최근 7일 소식) → pipeline.news 검사    → 맥 알림 "월 갱신 단서 준비됨"
      build_lines(기준일 유지) → verify.sh                 (값 변경은 세션에서 출처 확인 뒤)
      바뀐 것이 있으면 커밋·푸시 → Vercel 자동 배포
```

- 영상은 지금처럼 `lines.json`의 `videos`에, 소식은 따로 `data/news.json`(→ `public/data/news.json`)에 둔다 — 확인된 값과 자동 수집물을 파일로 가른다.
- 자동 실행은 어느 단계든 실패하면 커밋하지 않고 끝낸다. 기록은 `~/Library/Logs/seoul-rail-progress/`(저장소 밖).
- 매일 갱신의 유튜브 단계는 API 키를 쓰지 않는다(§5.3). 기록에 계정 정보를 남기지 않는다.

## 5.3 유튜브 수집 — ego lite (SPEC B2, v2.2)

![유튜브 수집 흐름](images/spec-youtube-ego.svg)

- `pipeline/ego.py`의 `EgoClient`가 기존 `Client`의 `search`·`select_batch`만 바꾼다. 저장 파일·묶음 선별·목록 밖 id 버리기·oEmbed 확인·누적 합치기는 `youtube.collect`를 그대로 쓴다.
- 브라우저 스크립트는 `ego-browser nodejs`에 표준 입력으로 넘긴다. 검색어·지시문은 코드에 JSON 글자로 이어 붙이지 않고 임시 파일로 둔 뒤 스크립트가 읽는다. 결과도 파일로 받는다.
- 작업 공간은 호출마다 하나 열고 성공·실패와 관계없이 닫는다. 로그인·사람 확인 화면일 때만 닫지 않고 사용자에게 넘긴다. 제한 시간이 있다. 시간이 지나면 브라우저 스크립트도 스스로 멈추게 한다(셸을 멈춰도 스크립트가 계속 도는 일이 있었다).
- 영상 제목·설명은 남이 쓴 글이다. Gemini 답은 JSON으로만 읽고 목록 안 id만 받는다. 답 속 지시나 링크는 따르지 않는다.
- 로그인 화면·사람 확인 화면·입력칸 없음은 실패로 끝낸다. 매일 갱신은 이전 영상을 두고 소식 단계로 넘어간다.

## 6. 리스크

| 리스크 | 대응 |
|--------|------|
| 구간별 개통 목표가 공식 자료에 없다 | "미정"으로 표시, 추정 금지. M0에서 확보율 측정 |
| OSM 선형이 구간 경계와 맞지 않는다 | 경계 역 좌표에서 자른다(geometry), 테스트로 고정 |
| OSM에 ②·③ 선형이 적다 | M0에서 확보율 측정, 개략 선형(F8)으로 보완 |
| LLM 수집 결과의 오류·낡은 정보 | 출처 링크를 직접 열어 대조한 값만 싣는다 |
| 브라우저 자동 조작이 사이트 화면 변경·로그인 만료로 깨진다 | 실패 이유를 남기고 사람 확인으로 넘긴다. 유튜브 단계만 실패하고 이전 영상을 유지하며, 소식·검증·게시는 브라우저 없이 끝까지 돈다 |
| 영상 링크가 죽는다 | 월 1회 갱신 때 링크 점검 |
| Overpass 응답이 크다·느리다 | 노선 종류별로 나눠 받기, 원본 캐시 |
| 도식 노선도 좌표 수작업 | M5로 분리, M4 배포 뒤 범위 재확인 |

## 7. M8 — 5차 국가철도망 수립안 반영 (SPEC v2.6)

```
research/ (공식 생중계 슬라이드 · 국토부 노선도 · 지자체 보도자료 — 주 세션이 직접 읽음)
   ↓ 주 세션이 값 작성
research/verify-part-*.json (새 구간) ─ build_lines → data/lines.json (plan_status: draft)
data/changes.json (변경 묶음: new · scope · rename · removed · candidate)
   ↓ 검사: pipeline/lines_schema.py · pipeline/changes_schema.py (가리키는 구간이 있는지)
   ↓ 개략 선형(경유지 좌표) · 도식 자리(schematic_hints)
public/data/*  →  src/lib/changes.ts → ChangeBanner · ChangeList · 표식(RailMap · SchematicView · 노선 고르기 · 일정 표) · LineDetail 비교 줄
```

| 순서 | 일 | 담당 | 완료 기준 |
|------|----|------|-----------|
| 1 | 계약 — `changes.json` 모양 · `plan_status`, 스키마 테스트(Red), `src/lib/changes.ts` 타입과 테스트(Red) | 주 세션 | 테스트가 실패하는 것 확인 |
| 2 | 데이터 층 — 스키마 검증기, `build_lines`가 `plan_status`를 싣기, 내보내기(`public/data/changes.json`) | Haiku ① | pytest 통과, 계약 · 테스트 손대지 않음 |
| 3 | 값 — 새 구간과 변경 항목(출처 · 기준일), 경유지 좌표, 도식 자리 | 주 세션 | `verify.sh py` 통과, 표본을 원문과 대조 |
| 4 | 화면 시안 → 사용자 합의 → DESIGN §6 | 주 세션 | 합의 기록 |
| 5 | 화면 — 띠 · 목록 · 표식 · 거르기 · 비교 줄(지도와 도식 둘 다) | Haiku ②(지도 쪽) · Haiku ③(목록 · 상세 쪽), 만나는 곳은 `changes.ts`로 고정 | vitest · lint · build 통과 |
| 6 | 검증 · 배포 — `verify.sh all` → Opus 1회(원문 표본 대조 · 화면 · 고시 전 표시가 빠진 곳) → main 합치기 → 배포 화면 확인 | Opus · 주 세션 | 배포 주소에서 띠 · 표식 확인 |
| 7 | 뒤따르는 갱신 — 12-08 광역교통 시행계획 공청회 단서(한 번짜리 예약), 확정 · 고시본 대조 | 주 세션 | `plan_status` 걷어 내기 |

- 작업은 별도 작업 폴더(브랜치 `feature/m8-rail-plan-5`)에서 한다 — 원래 폴더에 커밋 안 된 변경을 두면 매일 갱신이 멈춘다.
- 매일 갱신의 `build_lines`는 영상 · 소식만 바꾸므로 `plan_status` · `changes.json`과 부딪치지 않는다. 합칠 때 그날의 데이터 커밋 위로 다시 얹는다(rebase).
- 수립안 구간은 유튜브 검색 대상(공사 중 노선)이 아니다.
- 리스크: 노선도 게재본의 작은 역 이름을 읽지 못한다 → 읽힌 경유지만 쓰고 나머지는 고시본에서 보완. 고시본이 수립안과 달라질 수 있다 → 화면에 「고시 전」을 늘 밝히고 변경 목록에 이력을 남긴다.
