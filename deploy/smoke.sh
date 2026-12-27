#!/usr/bin/env bash
# 发布后冒烟 —— 任一检查非 200 即 exit 1
set -uo pipefail
SMOKE_BASE="${SMOKE_BASE:-http://127.0.0.1:8000}"
PATHS="${SMOKE_PATHS:-/ /api/health}"
fail=0
for p in $PATHS; do
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$SMOKE_BASE$p" || echo 000)
  printf 'GET %-18s -> %s\n' "$p" "$code"
  [ "$code" = "200" ] || fail=1
done
if [ "$fail" = 0 ]; then echo "smoke: OK"; else echo "smoke: FAILED"; exit 1; fi
