#!/bin/bash
# 매월 1일 09:30 (launchd) 월간 단서 수집. 결과는 research/monthly-<년-월>-leads.md 에 쓴다.
# 단서일 뿐이다 — 사람이 출처를 열어 확인한 뒤에만 lines.json 에 반영한다. git 작업은 하지 않는다.
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:/usr/bin:/bin"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"; }

MONTH="$(date +%Y-%m)"
OUT="research/monthly-$MONTH-leads.md"

if ! command -v codex >/dev/null 2>&1; then
  log "월간 단서: codex 를 찾지 못해 중단한다"
  exit 1
fi

if venv/bin/python -m pipeline.daily prompt-monthly \
    | codex exec --skip-git-repo-check -s workspace-write -c tools.web_search=true - > "$OUT"; then
  log "월간 단서: 완료 ($OUT)"
else
  rm -f -- "$OUT"
  log "월간 단서: codex 실패"
  exit 1
fi

osascript -e 'display notification "월 갱신 단서가 준비됐습니다" with title "seoul-rail-progress"' \
  || log "알림 표시 실패 (무시한다)"
