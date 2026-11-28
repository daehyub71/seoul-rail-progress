# CLAUDE.md — seoul-rail-progress

워크스페이스 규칙(`../CLAUDE.md`) 위에 이 프로젝트 고유 규칙을 덧붙인다. 충돌 시 이 문서가 우선한다.

**작업 시작 전 `docs/SPEC.md` → `docs/PLAN.md` → `docs/DESIGN.md` → `docs/TASKS.md` 순으로 읽는다.**

---

## 프로젝트 개요

수도권에서 새로 만들어지는 철도·지하철 노선을 **① 공사 중 · ② 확정 계획 · ③ 구상** 3등급으로 나눠
기존 노선도 위에 보여 주는 지도 사이트. 등급 사이의 차이를 보여 주는 것이 목적이다.

**기본 단위는 구간이다** — 같은 노선도 구간마다 단계와 개통 목표가 다르고, 그 차이를 보여 주는 것이 핵심이다.
구간은 개통 단위로 나눈다(공구 단위 아님). 개통 목표가 공식 자료에 없으면 "미정", 추정 금지.

현재 상태: **SPEC v1.9 · PLAN v0.4 · DESIGN v0.1 · TASKS (2026-11-28)** — M0~M4 완료(M0·M1·M2·M4 확인 대기), M6 완료 — 배포됨 https://seoul-rail-progress.vercel.app (깃허브 `daehyub71/seoul-rail-progress` 공개, main 푸시마다 자동 배포), M5(도식 노선도)는 실제 지도를 써 본 뒤 정하기로 보류. `data/lines.json` 노선 57 · 구간 74(공사 중 25 · 확정 계획 9 · 구상 40, 개통 목표가 있는 구간 21). 영상 17개 노선 66개. pytest 442 · vitest 233. Next 16.4.6. 사용자 결정 예외 두 건(동북선 2028-08, 신안산선 2단계 철회 보도)은 SPEC v1.9 변경 이력. 실측 기록은 `docs/MEASURE.md`.

화면 방향(사용자 참고 화면, 11-28): 어두운 실제 지도 위에 강조색 노선·역 이름표·구간 설명 상자·아래쪽 노선 고르기. 시안 데이터는 `docs/mockups/build_concept_data.py`로 OSM 원본(`data/raw/`, 커밋 안 함)에서 만든다.

문서 그림은 Codex로 만든다 — 프롬프트는 `docs/images/prompts/`(공통 양식 `common.txt` + 그림별), 넣기 전 직접 열어 라벨 대조.

---

## 자료 수집 분담 (2026-11-28 사용자 지시)

| 담당 | 맡는 일 |
|------|---------|
| ChatGPT (Codex CLI, `codex exec`) | 웹 검색 — 노선 목록, 단계, 고시·보도자료 출처 |
| YouTube Data API + Gemini | 유튜브 수집 — 검색은 유튜브 공식 API(`../utube-trend-tracer/.env`의 `YOUTUBE_API_KEY`, 읽기만), 선별은 **로그인된 Gemini 웹 앱(ego lite 브라우저)** 이 검색 결과 목록 안에서 한다(구독 한도 — API 무료 키는 하루 한도에 걸린다). 선별 결과를 `research/youtube-<기준일>-search-cache.json`의 `selections`에 넣고 `python -m pipeline.youtube`로 실재 확인 |
| ego lite 브라우저 (`ego-browser` 스킬) | `curl`로 읽히지 않는 출처 열기, 조작이 필요한 화면 검증, 로그인이 필요한 데이터·배포 설정 (SPEC §5.1 B1~B5) |
| Claude | 수집 지시, 출처 대조, 데이터 파일 작성, 코드 |

- 수집 결과는 **단서**다. `data/lines.json`에는 Claude가 출처 링크를 직접 열어 확인한 값만 넣는다.
- 수집 원문은 `research/`(ASCII 파일명)에 날짜와 함께 남긴다. 월 1회 다시 수집한다.
- **공개 저장소** — `.env.local`은 커밋하지 않는다. 키 값을 출력·로그에 남기지 않는다.

---

## 데이터 원칙

- 공정률(%) 숫자는 싣지 않는다 — 단계만.
- 구간마다 단계·개통 목표·출처 링크·기준일이 있어야 한다. 출처 없는 항목은 싣지 않는다.
- 선형은 OpenStreetMap에서 받아 GeoJSON으로 저장소에 고정한다. 화면에 OSM 출처(ODbL)를 표기한다.
- OSM에 없는 노선은 경유 역을 이은 개략 선형으로 그리고 "개략"임을 표시한다.

---

## 스택 (안 — PLAN에서 확정)

Next.js 16 · React 19 · TypeScript strict · Tailwind 4 · react-leaflet 5(`ssr: false` 동적 로드) · Vitest,
선형 수집은 Python 3.11+ 표준 라이브러리 파이프라인 · pytest. 서버·DB 없음.

---

## 에이전트 운영 (2026-11-28 사용자 지시)

- 모델: **계획은 Fable(주 세션), 검증은 Opus, 구현·개발은 Haiku.**
- 검증은 먼저 `scripts/verify.sh [py|web|all]`(단계별 한 줄 요약)로 하고, Opus 검증은 마지막에 한 번 — 그 출력·변경분·표본 대조만 본다.
- 구현 브리프는 좁고 구체적으로(파일 범위·시그니처·필요한 사실을 브리프에), 에이전트 사이에 긴 보고를 넘기지 않는다.
- 외부 호출(유튜브 검색 등)은 캐시해 다시 부르지 않는다.
