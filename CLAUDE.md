# CLAUDE.md — seoul-rail-progress

워크스페이스 규칙(`../CLAUDE.md`) 위에 이 프로젝트 고유 규칙을 덧붙인다. 충돌 시 이 문서가 우선한다.

**작업 시작 전 `docs/SPEC.md` → `docs/PLAN.md` → `docs/DESIGN.md` → `docs/TASKS.md` 순으로 읽는다.**

---

## 프로젝트 개요

수도권에서 새로 만들어지는 철도·지하철 노선을 **① 공사 중 · ② 확정 계획 · ③ 구상** 3등급으로 나눠
기존 노선도 위에 보여 주는 지도 사이트. 등급 사이의 차이를 보여 주는 것이 목적이다.

**기본 단위는 구간이다** — 같은 노선도 구간마다 단계와 개통 목표가 다르고, 그 차이를 보여 주는 것이 핵심이다.
구간은 개통 단위로 나눈다(공구 단위 아님). 개통 목표가 공식 자료에 없으면 "미정", 추정 금지.

현재 상태: **SPEC v2.6 · PLAN v0.6 · DESIGN v0.3 · TASKS (2026-12-04)** — M0~M7 완료, **M8 5차 국가철도망 수립안 반영(12-04 공청회, 확정 · 고시 전)** 진행 중: 새 구간 13개를 `plan_status: "draft"`(「수립안 · 고시 전」)로 싣고 `data/changes.json`(변경 묶음)으로 띠 · 목록 · NEW/바뀜 표식 · 이전→이후를 보인다. 남은 것: 12-08 광역교통 시행계획 공청회 반영(T8-10, 단서는 한 번짜리 예약이 모음) · 확정 고시본 대조(T8-11). 배포됨 https://seoul-rail-progress.vercel.app (깃허브 `daehyub71/seoul-rail-progress` 공개, main 푸시마다 자동 배포). `data/lines.json` 노선 64 · 구간 87(공사 중 25 · 확정 계획 9 · 구상 53, 개통 목표 23, 개략 선형 10). pytest 595 · vitest 363. 수립안 값의 근거는 공청회 발표 자료(국토부 공식 생중계 화면) · 국토부 제공 노선도 · 광역 지자체 보도자료만 — 언론 보도 · 영상 자막은 단서(SPEC §1.3). 사용자 결정 예외 두 건(동북선 2028-08, 신안산선 2단계 철회 보도)은 SPEC v1.9 변경 이력.

화면 방향(사용자 참고 화면, 11-28): 어두운 실제 지도 위에 강조색 노선·역 이름표·구간 설명 상자·아래쪽 노선 고르기. 시안 데이터는 `docs/mockups/build_concept_data.py`로 OSM 원본(`data/raw/`, 커밋 안 함)에서 만든다.

문서 그림은 Codex로 만든다 — 프롬프트는 `docs/images/prompts/`(공통 양식 `common.txt` + 그림별), 넣기 전 직접 열어 라벨 대조.

---

## 자료 수집 분담 (2026-11-28 사용자 지시)

| 담당 | 맡는 일 |
|------|---------|
| ChatGPT (Codex CLI, `codex exec`) | 웹 검색 — 노선 목록, 단계, 고시·보도자료 출처 |
| ego lite 브라우저 (유튜브 + Gemini 웹 앱) | 유튜브 수집 — **검색과 선별 모두 ego lite**로 한다(SPEC B2 v2.2, `pipeline/ego.py`, 매일 갱신 포함). 유튜브에서 직접 검색하고, 로그인된 Gemini 웹 앱이 그 목록 안에서 고른다. YouTube Data API·Gemini API는 쓰지 않고, 실패해도 API로 대신하지 않는다. 결과는 `research/youtube-YYYY-MM-DD.json` |
| ego lite 브라우저 (`ego-browser` 스킬) | `curl`로 읽히지 않는 출처 열기, 조작이 필요한 화면 검증, 로그인이 필요한 데이터·배포 설정 (SPEC §5.1 B1~B5) |
| Claude | 수집 지시, 출처 대조, 데이터 파일 작성, 코드 |

- 수집 결과는 **단서**다. `data/lines.json`에는 Claude가 출처 링크를 직접 열어 확인한 값만 넣는다.
- 수집 원문은 `research/`(ASCII 파일명)에 날짜와 함께 남긴다. 월 1회 다시 수집한다.
- **공개 저장소** — `.env.local`은 커밋하지 않는다. 키 값을 출력·로그에 남기지 않는다.

---

## 자동 갱신 (SPEC N6·O7, 2026-11-28 사용자 지시)

- **매일 09:00** 이 맥의 launchd(`com.seoulrailprogress.daily`)가 `scripts/daily_update.sh`를 돌린다: 유튜브 영상(공사 중 전 노선)·최근 소식을 모아 기계 검사를 통과한 것만 커밋·푸시한다(자동 배포). **`lines.json`의 단계·개통 목표는 자동으로 바뀌지 않는다.**
- **매월 1일 09:30** `com.seoulrailprogress.monthly`가 구간별 변화 단서를 `research/monthly-YYYY-MM-leads.md`에 만들고 맥 알림을 띄운다 — 값은 세션에서 출처를 열어 확인한 뒤에만 바꾼다.
- 매일 실행은 추적 파일에 커밋 안 된 변경이 있으면 건너뛴다 — **작업을 커밋하지 않고 두면 그날 갱신이 멈춘다.** 기록은 `~/Library/Logs/seoul-rail-progress/`.
- 예약 다시 등록: `scripts/launchd/*.template`의 `__REPO__`·`__HOME__`을 바꿔 `~/Library/LaunchAgents/`에 두고 `launchctl bootstrap gui/$(id -u) <plist>`.
- 소식 링크는 `pipeline/news.py`의 `ALLOWED_HOST_SUFFIXES`(허용 도메인)에 있는 곳만 실린다.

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
