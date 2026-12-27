#!/usr/bin/env bash
# 回滚到上一版：静态文件退回 web.prev，代码退回上一提交，重启后端并 reload nginx
set -euo pipefail
APP_DIR="${APP_DIR:-/opt/personal_management_system}"
REPO_DIR="$APP_DIR/repo"
WEB_DIR="$APP_DIR/web"
SERVICE="${SERVICE:-pms-backend}"

PREV="$(git -C "$REPO_DIR" rev-parse HEAD~1)"
echo "[rollback] 代码回滚到 $PREV"
git -C "$REPO_DIR" reset --hard "$PREV"

if [ -d "$WEB_DIR.prev" ]; then
  echo "[rollback] 静态文件退回上一版"
  rm -rf "$WEB_DIR.broken" || true
  [ -d "$WEB_DIR" ] && mv "$WEB_DIR" "$WEB_DIR.broken"
  mv "$WEB_DIR.prev" "$WEB_DIR"
fi

if command -v systemctl >/dev/null && systemctl list-unit-files 2>/dev/null | grep -q "^$SERVICE.service"; then
  systemctl restart "$SERVICE"
fi
if command -v nginx >/dev/null; then
  nginx -t && nginx -s reload
fi
echo "[rollback] 完成，当前提交 $(git -C "$REPO_DIR" rev-parse --short HEAD)"
