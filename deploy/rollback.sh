#!/usr/bin/env bash
# 回滚到上一提交并重建容器
set -euo pipefail
APP_DIR="${APP_DIR:-/opt/personal_management_system}"
REPO_DIR="$APP_DIR/repo"
COMPOSE_FILE="$REPO_DIR/deploy/docker-compose.yml"
ENV_FILE="$REPO_DIR/deploy/.env"

PREV="$(git -C "$REPO_DIR" rev-parse HEAD~1)"
echo "[rollback] 代码回滚到 $PREV"
git -C "$REPO_DIR" reset --hard "$PREV"
cd "$REPO_DIR/deploy"
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" up -d --build
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" ps
echo "[rollback] 完成，当前提交 $(git -C "$REPO_DIR" rev-parse --short HEAD)"
