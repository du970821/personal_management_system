#!/usr/bin/env bash
# 发布后冒烟 —— 任一 URL 非 200 即 exit 1
# 默认检查：后端健康接口（直接打 8000）+ 前端首页（经 nginx 80）
set -uo pipefail
URLS="${SMOKE_URLS:-http://127.0.0.1:8000/api/health http://127.0.0.1/}"
fail=0
for u in $URLS; do
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$u" || echo 000)
  printf 'GET %-38s -> %s\n' "$u" "$code"
  [ "$code" = "200" ] || fail=1
done
if [ "$fail" = 0 ]; then echo "smoke: OK"; else echo "smoke: FAILED"; exit 1; fi
