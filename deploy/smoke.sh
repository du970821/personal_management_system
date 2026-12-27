#!/usr/bin/env bash
# 发布后冒烟：默认检查 HTTPS 首页与 /api/v1/health；任一非 200 或 db != ok 即 exit 1
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${ENV_FILE:-$SCRIPT_DIR/.env}"

env_get() {
  local file="$1" key="$2" fallback="$3" value=""
  if [ -f "$file" ]; then
    value="$(grep -E "^${key}=" "$file" | tail -n 1 | cut -d= -f2- || true)"
    value="${value%$'\r'}"; value="${value#\"}"; value="${value%\"}"; value="${value#\'}"; value="${value%\'}"
  fi
  if [ -z "$value" ]; then value="$fallback"; fi
  printf '%s' "$value"
}

PORT="${PUBLIC_PORT:-$(env_get "$ENV_FILE" PUBLIC_PORT 18080)}"
URLS="${SMOKE_URLS:-https://127.0.0.1:$PORT/ https://127.0.0.1:$PORT/api/v1/health}"
INSECURE="${SMOKE_INSECURE:-1}"

fail=0
for u in $URLS; do
  args=(-sS --max-time 15 -o /tmp/pms-smoke-body.$$ -w '%{http_code}')
  case "$u" in
    https://*)
      if [ "$INSECURE" != "0" ]; then args+=(-k); fi
      ;;
  esac
  code=$(curl "${args[@]}" "$u" 2>/dev/null || echo 000)
  printf 'GET %-52s -> %s\n' "$u" "$code"
  if [ "$code" != "200" ]; then
    fail=1
  fi
  case "$u" in
    */api/v1/health)
      if [ "$code" = "200" ]; then
        if ! grep -Eq '"db"[[:space:]]*:[[:space:]]*"ok"' /tmp/pms-smoke-body.$$ 2>/dev/null; then
          echo "health check db != ok"
          fail=1
        fi
      fi
      ;;
  esac
done
rm -f /tmp/pms-smoke-body.$$

if [ "$fail" = 0 ]; then
  echo "smoke: OK"
  exit 0
else
  echo "smoke: FAILED"
  exit 1
fi
