#!/usr/bin/env bash
# 本机发布脚本 —— personal_management_system（前端 Vue3+ElementPlus / 后端 FastAPI）
# 运行位置：目标机（117.72.166.35 本机）。入口：bash deploy/deploy.sh [--dry-run]
# 幂等：可反复执行；失败即退出（set -e），不会半途继续。
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/personal_management_system}"   # 部署根目录
REPO_DIR="$APP_DIR/repo"                                 # 代码检出
WEB_DIR="$APP_DIR/web"                                   # nginx 静态根（本轮构建产物）
REPO_URL="${REPO_URL:-https://github.com/du970821/personal_management_system.git}"
BRANCH="${BRANCH:-main}"
VENV="$APP_DIR/venv"
SERVICE="${SERVICE:-pms-backend}"                        # systemd 单元名

DRY_RUN=0; [ "${1:-}" = "--dry-run" ] && DRY_RUN=1
say(){ printf '[deploy] %s\n' "$*"; }
run(){ if [ "$DRY_RUN" = 1 ]; then printf '[dry-run] %s\n' "$*"; else "$@"; fi; }

# 0. 前置检查
if [ ! -f "$REPO_DIR/backend/main.py" ] && [ ! -f "$REPO_DIR/frontend/package.json" ]; then
  say "仓库里既没有 backend/main.py 也没有 frontend/package.json，无法发布"
  exit 2
fi

# 1. 同步代码（公开仓库 HTTPS 拉取，无需令牌）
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

# 2. 后端：虚拟环境 + 依赖
if [ -f "$REPO_DIR/backend/requirements.txt" ]; then
  say "安装后端依赖"
  run bash -c "[ -x '$VENV/bin/python' ] || python3 -m venv '$VENV'"
  run "$VENV/bin/pip" install -q --upgrade pip
  run "$VENV/bin/pip" install -q -r "$REPO_DIR/backend/requirements.txt"
fi

# 3. 前端：构建 → 备份上一版 → 切换静态根
if [ -f "$REPO_DIR/frontend/package.json" ]; then
  say "构建前端"
  run bash -c "cd '$REPO_DIR/frontend' && (npm ci || npm install) && npm run build"
  if [ -d "$REPO_DIR/frontend/dist" ]; then
    say "切换静态文件（上一版保留在 web.prev）"
    run rm -rf "$WEB_DIR.prev"
    if [ -d "$WEB_DIR" ]; then run mv "$WEB_DIR" "$WEB_DIR.prev"; fi
    run mkdir -p "$WEB_DIR"
    run bash -c "cp -r '$REPO_DIR/frontend/dist/.' '$WEB_DIR/'"
  else
    say "未找到 frontend/dist，跳过静态切换"; 
  fi
fi

# 4. 后端重启
if command -v systemctl >/dev/null && systemctl list-unit-files 2>/dev/null | grep -q "^$SERVICE.service"; then
  say "重启 $SERVICE"
  run systemctl restart "$SERVICE"
else
  say "未找到 systemd 单元 $SERVICE（本次只更新了文件，未重启后端）"
fi

# 5. nginx 校验 + reload
if command -v nginx >/dev/null; then
  run nginx -t
  run nginx -s reload
fi

COMMIT="$(git -C "$REPO_DIR" rev-parse --short HEAD 2>/dev/null || echo unknown)"
say "发布完成 commit=$COMMIT"
printf '%s\n' "$COMMIT" > "$APP_DIR/.current_commit"
