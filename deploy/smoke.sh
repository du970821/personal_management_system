#!/usr/bin/env bash
# 发布后冒烟 —— 任一 URL 非 200 即 exit 1
# 默认：nginx 首页（同域前端）+ FastAPI 健康接口（/api/v1/health）
set -uo pipefail
PORT="${PUBLIC_PORT:-18080}"
URLS="${SMOKE_URLS:-http://127.0.0.1:$PORT/ http://127.0.0.1:$PORT/api/v1/health}"
fail=0
for u in $URLS; do
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 "$u" || echo 000)
  printf 'GET %-42s -> %s\n' "$u" "$code"
  [ "$code" = "200" ] || fail=1
done
if [ "$fail" = 0 ]; then echo "smoke: OK"; else echo "smoke: FAILED"; exit 1; fi
