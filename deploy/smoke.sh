#!/usr/bin/env bash
# 发布后冒烟：检查首页、健康检查与无状态认证/注册校验；任一项失败即 exit 1。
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
TLS_MODE="${TLS_MODE:-$(env_get "$ENV_FILE" TLS_MODE selfsigned)}"
PUBLIC_URL_VAL="${PUBLIC_URL:-$(env_get "$ENV_FILE" PUBLIC_URL "")}"

SCHEME="https"
if [ "$TLS_MODE" = "none" ]; then
  SCHEME="http"
fi
case "$PUBLIC_URL_VAL" in
  http://*) SCHEME="http" ;;
esac

URLS="${SMOKE_URLS:-$SCHEME://127.0.0.1:$PORT/ $SCHEME://127.0.0.1:$PORT/api/v1/health}"
INSECURE="${SMOKE_INSECURE:-1}"

body_file="$(mktemp /tmp/pms-smoke-body.XXXXXX)"
header_file="$(mktemp /tmp/pms-smoke-headers.XXXXXX)"
trap 'rm -f "$body_file" "$header_file"' EXIT

fail=0

curl_args() {
  local url="$1"
  local -n _args="$2"
  _args=(-sS --max-time 15 -o "$body_file" -D "$header_file" -w '%{http_code}')
  case "$url" in
    https://*)
      if [ "$INSECURE" != "0" ]; then _args+=(-k); fi
      ;;
  esac
}

for u in $URLS; do
  args=()
  curl_args "$u" args
  code=$(curl "${args[@]}" "$u" 2>/dev/null || echo 000)
  printf 'GET %-52s -> %s\n' "$u" "$code"
  if [ "$code" != "200" ]; then
    fail=1
  fi
  case "$u" in
    */api/v1/health)
      if [ "$code" = "200" ]; then
        if ! grep -Eq '"db"[[:space:]]*:[[:space:]]*"ok"' "$body_file" 2>/dev/null; then
          echo "health check db != ok"
          fail=1
        fi
      fi
      ;;
  esac
done

first_url=""
for u in $URLS; do
  first_url="$u"
  break
done
base_url="$(printf '%s' "$first_url" | sed -E 's#^(https?://[^/]+).*#\1#')"
if ! [[ "$base_url" =~ ^https?://[^/]+$ ]]; then
  echo "smoke: 无法从 SMOKE_URLS 推导基址"
  fail=1
else
  # Unauthenticated protected endpoint must return 401.
  args=()
  curl_args "$base_url/api/v1/auth/me" args
  code=$(curl "${args[@]}" "$base_url/api/v1/auth/me" 2>/dev/null || echo 000)
  printf 'GET %-52s -> %s (expect 401)\n' "$base_url/api/v1/auth/me" "$code"
  if [ "$code" != "401" ] || ! grep -q 'UNAUTHENTICATED' "$body_file" 2>/dev/null; then
    echo "auth/me unauthenticated check failed"
    fail=1
  fi

  args=()
  curl_args "$base_url/api/v1/brands" args
  code=$(curl "${args[@]}" "$base_url/api/v1/brands" 2>/dev/null || echo 000)
  printf 'GET %-52s -> %s (expect 401)\n' "$base_url/api/v1/brands" "$code"
  if [ "$code" != "401" ]; then
    echo "brands unauthenticated check failed"
    fail=1
  fi

  # Invalid registration payload must be rejected with 422 without creating an account.
  args=()
  curl_args "$base_url/api/v1/auth/register" args
  code=$(curl "${args[@]}" -X POST \
    -H 'Content-Type: application/json' \
    --data '{"email":"not-an-email","password":"short"}' \
    "$base_url/api/v1/auth/register" 2>/dev/null || echo 000)
  printf 'POST %-51s -> %s (expect 422)\n' "$base_url/api/v1/auth/register" "$code"
  if [ "$code" != "422" ] || ! grep -q 'VALIDATION_ERROR' "$body_file" 2>/dev/null; then
    echo "register validation check failed"
    fail=1
  fi

  # Retired TOTP verification endpoint must be gone: unauthenticated -> 401 UNAUTHENTICATED,
  # never an MFA cookie or a TOTP-specific error code.
  args=()
  curl_args "$base_url/api/v1/auth/totp/verify" args
  code=$(curl "${args[@]}" -X POST \
    -H 'Content-Type: application/json' \
    --data '{"code":"000000"}' \
    "$base_url/api/v1/auth/totp/verify" 2>/dev/null || echo 000)
  printf 'POST %-51s -> %s (expect 401 UNAUTHENTICATED, no pms_mfa)\n' "$base_url/api/v1/auth/totp/verify" "$code"
  if [ "$code" != "401" ] || ! grep -q 'UNAUTHENTICATED' "$body_file" 2>/dev/null; then
    echo "retired TOTP endpoint check failed"
    fail=1
  fi
  if grep -qi '^set-cookie:.*pms_mfa=' "$header_file" 2>/dev/null; then
    echo "retired TOTP endpoint still sets pms_mfa cookie"
    fail=1
  fi
fi

if [ "$fail" = 0 ]; then
  echo "smoke: OK"
  exit 0
else
  echo "smoke: FAILED"
  exit 1
fi
