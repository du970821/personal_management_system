#!/bin/sh
set -eu

CERT_DIR="/etc/nginx/certs"
CERT_FILE="$CERT_DIR/tls.crt"
KEY_FILE="$CERT_DIR/tls.key"
TLS_MODE="${TLS_MODE:-selfsigned}"
PUBLIC_HOST="${PUBLIC_HOST:-127.0.0.1}"

mkdir -p "$CERT_DIR" /tmp/nginx
chmod 700 "$CERT_DIR" 2>/dev/null || true

if [ "$TLS_MODE" = "none" ]; then
  # Plain HTTP mode: no certificate needed, serve the same app over http://
  # by stripping the TLS directives from the stock nginx config.
  : > /tmp/pms-hsts.conf
  sed -e 's/listen 8443 ssl;/listen 8443;/' \
      -e '/ssl_certificate/d' \
      -e '/ssl_protocols/d' \
      -e '/ssl_prefer_server_ciphers/d' \
      -e '/ssl_session_cache/d' \
      -e '/ssl_session_timeout/d' \
      -e 's/X-Forwarded-Proto https/X-Forwarded-Proto http/' \
      /etc/nginx/nginx.conf > /tmp/nginx.conf
  exec nginx -c /tmp/nginx.conf -g 'daemon off;'
fi

if [ "$TLS_MODE" = "provided" ]; then
  SRC_CERT="${TLS_CERT_PATH:-}"
  SRC_KEY="${TLS_KEY_PATH:-}"
  if [ -z "$SRC_CERT" ] || [ -z "$SRC_KEY" ] || [ ! -r "$SRC_CERT" ] || [ ! -r "$SRC_KEY" ]; then
    echo "[nginx-entrypoint] TLS_MODE=provided but TLS_CERT_PATH/TLS_KEY_PATH missing or unreadable" >&2
    exit 2
  fi
  if [ "$SRC_CERT" != "$CERT_FILE" ]; then cp "$SRC_CERT" "$CERT_FILE"; fi
  if [ "$SRC_KEY" != "$KEY_FILE" ]; then cp "$SRC_KEY" "$KEY_FILE"; fi
else
  if [ ! -s "$CERT_FILE" ] || [ ! -s "$KEY_FILE" ]; then
    echo "[nginx-entrypoint] generating self-signed certificate for $PUBLIC_HOST"
    case "$PUBLIC_HOST" in
      *[!0-9.]*)
        SAN="DNS:${PUBLIC_HOST},DNS:localhost,IP:127.0.0.1"
        ;;
      *)
        SAN="IP:${PUBLIC_HOST},IP:127.0.0.1,DNS:localhost"
        ;;
    esac
    umask 077
    openssl req -x509 -nodes -newkey rsa:2048 -days 825 \
      -keyout "$KEY_FILE" -out "$CERT_FILE" \
      -subj "/CN=${PUBLIC_HOST}" \
      -addext "subjectAltName=${SAN}" >/dev/null 2>&1
    chmod 600 "$KEY_FILE"
    chmod 644 "$CERT_FILE"
  fi
fi

if [ "${TLS_HSTS:-false}" = "true" ]; then
  printf '%s\n' 'add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;' > /tmp/pms-hsts.conf
else
  : > /tmp/pms-hsts.conf
fi

exec nginx -g 'daemon off;'
