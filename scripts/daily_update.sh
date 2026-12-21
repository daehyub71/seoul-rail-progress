#!/bin/bash
# 매일 자동 갱신 (launchd 09:00). 순서: 작업 트리 확인 → pull → 유튜브 → 소식 → 재구성 → 검증 → 커밋·푸시.
# 사용: scripts/daily_update.sh [--dry-run] [--no-collect]
#   --dry-run     수집·재구성·검증까지 하고 커밋·푸시는 하지 않는다(커밋될 파일만 보여 준다).
#   --no-collect  유튜브·소식 수집을 건너뛴다(나머지 단계 시험용).
# 실패한 실행은 이번 실행이 만든 갱신 파일만 되돌린다 — 검증이 깨진 상태는 커밋하지 않는다.
# codex 는 읽기 전용 샌드박스 + 빈 임시 폴더에서 돌린다 — 웹 글의 지시가 저장소를 고치지 못하게 한다.
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:/usr/bin:/bin"
# node·npm·codex 는 nvm 아래에 있다 — launchd 는 셸 설정을 읽지 않으므로 가장 높은 버전의 bin 을 직접 넣는다
for d in "$HOME"/.nvm/versions/node/*/bin; do [ -d "$d" ] && NVM_BIN="$d"; done
[ -n "${NVM_BIN:-}" ] && export PATH="$NVM_BIN:$PATH"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"; }
# 사람이 봐야 할 실패를 맥 알림으로 띄운다 (실패해도 무시한다)
notify() {
  osascript -e 'on run argv' \
    -e 'display notification (item 1 of argv) with title "seoul-rail-progress"' \
    -e 'end run' "$1" >/dev/null 2>&1 || true
}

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

# 갱신 파일 목록 — 되돌리기·커밋은 이 목록 안에서만 한다
DATA_PATHS=(
  data/lines.json public/data/lines.json public/data/sections.geojson
  data/news.json public/data/news.json
  research/youtube-latest.json "research/youtube-$TODAY.json" "research/youtube-$TODAY.md"
  "research/youtube-$TODAY-search-cache.json" "$NEWS_MD"
)

# 잠금: 다른 실행이 돌고 있으면(2시간 안) 이번 실행은 건너뛴다
LOCK_DIR="$ROOT/.daily.lock"
if ! mkdir "$LOCK_DIR" 2>/dev/null; then
  lock_mtime="$(stat -f %m "$LOCK_DIR" 2>/dev/null || echo 0)"
  lock_age=$(( $(date +%s) - lock_mtime ))
  if [ "$lock_age" -lt 7200 ]; then
    log "잠금 파일($LOCK_DIR)이 있어 이번 실행은 건너뛴다 — 다른 실행이 돌고 있다"
    exit 0
  fi
  log "오래된 잠금 파일(2시간 넘음)을 지우고 다시 잡는다"
  rm -rf -- "$LOCK_DIR"
  mkdir "$LOCK_DIR"
fi
trap 'rm -rf -- "$LOCK_DIR"' EXIT

# 이번 실행 전에 이미 있던 미추적 파일 — 되돌릴 때와 커밋 전 검사에서 건드리지 않는다
PRE_UNTRACKED="$(git ls-files --others --exclude-standard)"

. "$ROOT/scripts/ego_space.sh"
# codex 를 읽기 전용 샌드박스 · 빈 임시 폴더에서 돌린다 (프롬프트는 stdin, 답은 $1 파일)
run_codex() {
  local out="$1" dir rc=0 space
  space="seoul-rail $(date +%Y%m%d-%H%M%S)"
  dir="$(mktemp -d)"
  with_ego_rule "$space" | codex exec --skip-git-repo-check -s read-only -C "$dir" -c tools.web_search=true - > "$out" || rc=$?
  close_ego_space "$space"
  rm -rf -- "$dir"
  return "$rc"
}

# 이번 실행이 만든 갱신 파일만 원래대로 돌린다 (추적 파일은 그 경로만 checkout, 새 파일은 삭제)
revert_run() {
  log "되돌리기: 이번 실행이 만든 갱신 파일만 원래대로 돌린다"
  local p
  for p in "${DATA_PATHS[@]}"; do
    if git ls-files --error-unmatch -- "$p" >/dev/null 2>&1; then
      git checkout -- "$p" || true
    elif [[ "$p" == *-search-cache.json ]]; then
      # 아직 커밋 안 된 검색 저장 파일은 남긴다 — 같은 날 다시 돌릴 때 search 를 또 부르지 않는다
      # (추적 중인 것은 위에서 되돌린다 — 남기면 다음 날 "커밋 안 된 변경"으로 실행이 멈춘다)
      continue
    elif [ -e "$p" ] && ! printf '%s\n' "$PRE_UNTRACKED" | grep -qxF -- "$p"; then
      rm -f -- "$p"
    fi
  done
}

on_error() {
  trap - ERR
  log "중단: 예기치 않은 오류 — 이번 실행의 갱신 파일을 되돌린다"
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

# 2) 원격 최신화 (빨리 감기만 허용) 후, 원격과 갈라졌거나 앞서 있으면 멈춘다
if ! git pull --ff-only; then
  log "2 pull: 실패 — 원격과 맞지 않는다(수동 확인 필요)"
  notify "git pull 실패 — 수동 확인이 필요하다"
  exit 1
fi
if ! COUNTS="$(git rev-list --left-right --count '@{u}...HEAD' 2>/dev/null)"; then
  log "2 pull: 업스트림을 확인하지 못했다 — 중단"
  notify "업스트림 확인 실패 — 수동 확인이 필요하다"
  exit 1
fi
read -r BEHIND_N AHEAD_N <<< "$COUNTS"
if [ "$AHEAD_N" -gt 0 ]; then
  log "2 pull: 로컬이 원격과 갈라졌거나 앞서 있다(앞선 커밋 ${AHEAD_N}개, 뒤처진 커밋 ${BEHIND_N}개) — 중단"
  notify "로컬 저장소가 원격과 갈라졌다 — 수동 확인이 필요하다"
  exit 1
fi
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

# 4) 소식 — 이미 있으면 덮어쓰지 않고, codex 가 없거나 실패하면 건너뛴다
if [ "$NO_COLLECT" -eq 1 ]; then
  log "4 소식: --no-collect 로 건너뛴다"
elif [ -e "$NEWS_MD" ]; then
  log "4 소식: $NEWS_MD 가 이미 있어 건너뛴다 (덮어쓰지 않는다)"
elif ! command -v codex >/dev/null 2>&1; then
  log "4 소식: codex 를 찾지 못해 건너뛴다"
elif venv/bin/python -m pipeline.daily prompt-news | run_codex "$NEWS_MD"; then
  if venv/bin/python -m pipeline.news --candidates "$NEWS_MD" --today "$TODAY"; then
    log "4 소식: 완료"
  else
    log "4 소식: 후보 병합 실패 — 건너뛴다"
  fi
else
  rm -f -- "$NEWS_MD"
  log "4 소식: codex 실패 — 건너뛴다"
fi

# 5) 재구성 — 검증된 데이터의 기준일(as_of)은 매일 옮기지 않는다. 영상은 누적 파일 latest 를 쓴다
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
for p in "${DATA_PATHS[@]}"; do
  if [ -e "$p" ]; then PATHS+=("$p"); fi
done

# 7a) 갱신 목록 밖의 변경(추적·미추적, 이번 실행 전부터 있던 미추적 파일 제외)이 있으면 커밋하지 않는다
OUTSIDE=""
while IFS= read -r line; do
  [ -z "$line" ] && continue
  path="${line:3}"
  in_list=0
  for p in "${DATA_PATHS[@]}"; do
    if [ "$path" = "$p" ]; then in_list=1; fi
  done
  if [ "$in_list" -eq 0 ]; then
    if [ "${line:0:2}" = "??" ] && printf '%s\n' "$PRE_UNTRACKED" | grep -qxF -- "$path"; then
      continue
    fi
    OUTSIDE="$OUTSIDE$line"$'\n'
  fi
done < <(git status --porcelain --untracked-files=all)
if [ -n "$OUTSIDE" ]; then
  log "7 커밋: 갱신 목록 밖의 변경이 있어 커밋하지 않는다 — 되돌리고 끝낸다"
  printf '%s' "$OUTSIDE"
  revert_run
  exit 0
fi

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
if ! git push; then
  log "7 푸시: 실패 — 커밋은 로컬에 남아 있다"
  notify "git push 실패 — 로컬 커밋은 남아 있다"
  exit 1
fi
log "7 푸시: 완료"
