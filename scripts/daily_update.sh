#!/bin/bash
# 매일 자동 갱신 (launchd 09:00). 순서: 작업 트리 확인 → pull → 유튜브 → 소식 → 재구성 → 검증 → 커밋·푸시.
# 사용: scripts/daily_update.sh [--dry-run] [--no-collect]
#   --dry-run     수집·재구성·검증까지 하고 커밋·푸시는 하지 않는다(커밋될 파일만 보여 준다).
#   --no-collect  유튜브·소식 수집을 건너뛴다(나머지 단계 시험용).
# 실패한 실행은 이번 실행이 만든 변경을 되돌린다 — 검증이 깨진 상태는 커밋하지 않는다.
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:/usr/bin:/bin"
# node·npm·codex 는 nvm 아래에 있다 — launchd 는 셸 설정을 읽지 않으므로 가장 높은 버전의 bin 을 직접 넣는다
for d in "$HOME"/.nvm/versions/node/*/bin; do [ -d "$d" ] && NVM_BIN="$d"; done
[ -n "${NVM_BIN:-}" ] && export PATH="$NVM_BIN:$PATH"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"; }

DRY_RUN=0
NO_COLLECT=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=1 ;;
    --no-collect) NO_COLLECT=1 ;;
    *) log "알 수 없는 옵션: $arg"; exit 2 ;;
  esac
done

TODAY="$(date +%Y-%m-%d)"
NEWS_MD="research/news-$TODAY.md"

# 이번 실행 전에 이미 있던 research/ 미추적 파일 — 되돌릴 때 건드리지 않는다
BEFORE_UNTRACKED="$(git ls-files --others --exclude-standard -- research/)"

revert_run() {
  log "되돌리기: 이번 실행이 바꾼 파일을 원래대로 돌린다"
  git checkout -- . || true
  local f
  while IFS= read -r f; do
    [ -z "$f" ] && continue
    if ! printf '%s\n' "$BEFORE_UNTRACKED" | grep -qxF -- "$f"; then
      rm -f -- "$f"
    fi
  done < <(git ls-files --others --exclude-standard -- research/)
}

on_error() {
  trap - ERR
  log "중단: 예기치 않은 오류 — 이번 실행의 변경을 되돌린다"
  revert_run
  exit 1
}
trap on_error ERR

# 1) 추적 중인 파일에 커밋 안 된 변경이 있으면 실행하지 않는다 (무관한 작업이 섞이지 않도록)
if ! git diff --quiet || ! git diff --cached --quiet; then
  log "1 작업 트리: 추적 파일에 커밋 안 된 변경이 있어 실행을 건너뛴다"
  exit 0
fi
log "1 작업 트리: 깨끗함"

# 2) 원격 최신화 (빨리 감기만 허용)
git pull --ff-only
log "2 pull: 완료"

# 3) 유튜브 — 실패해도 건너뛴다. 오늘 파일이 있으면 누적 파일에 합친다(실패한 노선은 이전 영상 유지)
if [ "$NO_COLLECT" -eq 0 ]; then
  if venv/bin/python -m pipeline.daily youtube --today "$TODAY"; then
    log "3 유튜브: 완료"
  else
    log "3 유튜브: 실패 — 건너뛴다(있는 영상만 누적)"
  fi
else
  log "3 유튜브: --no-collect 로 건너뛴다"
fi
# 누적 파일이 없으면 기준일 파일로 만들어 둔다 — 수집이 실패했어도 항상 실행한다
venv/bin/python -m pipeline.daily merge-videos --today "$TODAY"

# 4) 소식 — codex 가 없거나 실패하면 건너뛴다
if [ "$NO_COLLECT" -eq 0 ]; then
  if ! command -v codex >/dev/null 2>&1; then
    log "4 소식: codex 를 찾지 못해 건너뛴다"
  elif venv/bin/python -m pipeline.daily prompt-news \
      | codex exec --skip-git-repo-check -s workspace-write -c tools.web_search=true - > "$NEWS_MD"; then
    if venv/bin/python -m pipeline.news --candidates "$NEWS_MD" --today "$TODAY"; then
      log "4 소식: 완료"
    else
      log "4 소식: 후보 병합 실패 — 건너뛴다"
    fi
  else
    rm -f -- "$NEWS_MD"
    log "4 소식: codex 실패 — 건너뛴다"
  fi
else
  log "4 소식: --no-collect 로 건너뛴다"
fi

# 5) 재구성 — 검증된 데이터의 기준일(as_of)은 매일 옮기지 않는다
AS_OF="$(venv/bin/python -c 'import json; print(json.load(open("data/lines.json", encoding="utf-8"))["as_of"])')"
if ! venv/bin/python -m pipeline.build_lines --as-of "$AS_OF" --youtube-date latest; then
  log "5 재구성: 실패"
  revert_run
  exit 1
fi
log "5 재구성: 완료 (기준일 $AS_OF, 영상 누적 파일 latest)"

# 6) 검증 — 실패하면 되돌리고 끝낸다
VERIFY_LOG="$(mktemp)"
if scripts/verify.sh all > "$VERIFY_LOG" 2>&1; then
  log "6 검증: 통과"
  rm -f -- "$VERIFY_LOG"
else
  log "6 검증: 실패 — 마지막 출력은 다음과 같다"
  tail -40 "$VERIFY_LOG"
  rm -f -- "$VERIFY_LOG"
  revert_run
  exit 1
fi

# 7) 이번 갱신 파일만 커밋·푸시
PATHS=()
for p in data/lines.json public/data/lines.json public/data/sections.geojson \
    data/news.json public/data/news.json "$NEWS_MD" \
    research/youtube-latest.json "research/youtube-$TODAY.json" \
    "research/youtube-$TODAY-search-cache.json"; do
  if [ -e "$p" ]; then PATHS+=("$p"); fi
done
CHANGES=""
if [ "${#PATHS[@]}" -gt 0 ]; then
  CHANGES="$(git status --porcelain -- "${PATHS[@]}")"
fi
if [ -z "$CHANGES" ]; then
  log "7 커밋: 변화 없음"
  exit 0
fi
if [ "$DRY_RUN" -eq 1 ]; then
  log "7 커밋: --dry-run — 커밋될 파일은 다음과 같다(커밋·푸시는 하지 않는다)"
  printf '%s\n' "$CHANGES"
  exit 0
fi
git add -- "${PATHS[@]}"
git commit -q -m "data: daily videos and news $TODAY" -- "${PATHS[@]}"
log "7 커밋: 완료"
git push
log "7 푸시: 완료"
