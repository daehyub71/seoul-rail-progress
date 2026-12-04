#!/bin/bash
# 전체 검증을 돌리고 단계마다 한 줄로 요약한다. 실패한 단계만 마지막 출력 25줄을 보여 준다.
# 사용: scripts/verify.sh [py|web|all]   (기본 all)
cd "$(dirname "$0")/.." || exit 1
mode="${1:-all}"; fail=0
run() {
  local name="$1"; shift
  local out; out="$("$@" 2>&1)"; local code=$?
  if [ $code -eq 0 ]; then echo "OK   $name — $(echo "$out" | grep -v '^$' | tail -1 | cut -c1-90)"
  else echo "FAIL $name (exit $code)"; echo "$out" | tail -25; fail=1; fi
}
if [ "$mode" != web ]; then
  run ruff venv/bin/ruff check .
  run mypy venv/bin/mypy
  run pytest venv/bin/pytest -q
  run lines_schema venv/bin/python -m pipeline.lines_schema data/lines.json --osm public/data/new_osm.geojson --sections public/data/sections.geojson
  run lines_copy cmp data/lines.json public/data/lines.json
  run changes venv/bin/python -m pipeline.changes_schema data/changes.json --lines data/lines.json
  run changes_copy cmp data/changes.json public/data/changes.json
  run schematic venv/bin/python -m pipeline.schematic --check
  run news venv/bin/python -m pipeline.news --check
fi
if [ "$mode" != py ]; then
  run eslint npm run lint
  run vitest npx vitest run
  run build npm run build
fi
exit $fail
