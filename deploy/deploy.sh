#!/usr/bin/env bash
# 个人管理系统发布脚本（Docker Compose：postgres + fastapi + nginx 同域前端）
# 运行位置：目标机（117.72.166.35 本机）。入口：bash deploy.sh [--dry-run]
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/personal_management_system}"
REPO_DIR="$APP_DIR/repo"
COMPOSE_FILE="$REPO_DIR/deploy/docker-compose.yml"
ENV_FILE="$REPO_DIR/deploy/.env"
REPO_URL="${REPO_URL:-https://github.com/du970821/personal_management_system.git}"
BRANCH="${BRANCH:-main}"
PUBLIC_PORT="${PUBLIC_PORT:-18080}"

DRY_RUN=0; [ "${1:-}" = "--dry-run" ] && DRY_RUN=1
say(){ printf '[deploy] %s\n' "$*"; }
run(){ if [ "$DRY_RUN" = 1 ]; then printf '[dry-run] %s\n' "$*"; else "$@"; fi; }

command -v docker >/dev/null || { say "缺少 docker"; exit 2; }

# 1. 同步代码
run mkdir -p "$APP_DIR"
if [ ! -d "$REPO_DIR/.git" ]; then
  say "首次克隆 $REPO_URL"
  run git clone --branch "$BRANCH" "$REPO_URL" "$REPO_DIR"
else
  say "更新代码 origin/$BRANCH"
  run git -C "$REPO_DIR" fetch --prune origin
  run git -C "$REPO_DIR" checkout -q "$BRANCH"
  run git -C "$REPO_DIR" reset --hard "origin/$BRANCH"
fi

# 2. 前置检查
if [ ! -f "$COMPOSE_FILE" ]; then
  say "仓库里没有 deploy/docker-compose.yml，无法发布"; exit 2
fi
if [ ! -f "$ENV_FILE" ]; then
  if [ -f "$REPO_DIR/deploy/.env.example" ]; then
    say "首次发布：由 .env.example 生成 deploy/.env（部署后请补充真实配置）"
    run cp "$REPO_DIR/deploy/.env.example" "$ENV_FILE"
  else
    say "缺少 deploy/.env 与 deploy/.env.example"; exit 2
  fi
fi

# 3. 构建并启动
say "docker compose up -d --build"
run bash -c "cd '$REPO_DIR/deploy' && docker compose -f '$COMPOSE_FILE' --env-file '$ENV_FILE' up -d --build"

# 4. 查看状态
say "容器状态"
run bash -c "cd '$REPO_DIR/deploy' && docker compose -f '$COMPOSE_FILE' --env-file '$ENV_FILE' ps"

COMMIT="$(git -C "$REPO_DIR" rev-parse --short HEAD 2>/dev/null || echo unknown)"
say "发布完成 commit=$COMMIT 公网端口=$PUBLIC_PORT"
printf '%s\n' "$COMMIT" > "$APP_DIR/.current_commit"
