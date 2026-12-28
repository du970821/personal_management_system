#!/usr/bin/env bash
# 首次初始化：确保容器运行、迁移、创建/定位管理员（无 TOTP）、可选示例数据
# 用法：bash deploy/init.sh [--demo] [--reset-password]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMPOSE_FILE="$SCRIPT_DIR/docker-compose.yml"
ENV_FILE="$SCRIPT_DIR/.env"
DEMO=0
RESET_PASSWORD=0
for arg in "$@"; do
  case "$arg" in
    --demo) DEMO=1 ;;
    --reset-password) RESET_PASSWORD=1 ;;
    --reset-totp) echo "[init] TOTP 已移除；请使用 --reset-password 重置密码" >&2; exit 2 ;;
    *) echo "未知参数: $arg" >&2; exit 2 ;;
  esac
done

dc() {
  (cd "$SCRIPT_DIR" && docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" "$@")
}

[ -f "$ENV_FILE" ] || { echo "缺少 deploy/.env，请先准备配置并运行 bash deploy/deploy.sh" >&2; exit 2; }
command -v docker >/dev/null || { echo "缺少 docker" >&2; exit 2; }

mkdir -p "$SCRIPT_DIR/certs"
chmod 700 "$SCRIPT_DIR/certs" 2>/dev/null || true
if [ "$(id -u)" = "0" ]; then
  chown -R 101:101 "$SCRIPT_DIR/certs" 2>/dev/null || true
fi

echo "[init] 确保 db/backend 运行"
dc up -d db backend
for i in $(seq 1 60); do
  cid="$(dc ps -q backend 2>/dev/null || true)"
  if [ -n "$cid" ]; then
    health="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$cid" 2>/dev/null || echo unknown)"
    if [ "$health" = "healthy" ]; then break; fi
  fi
  sleep 3
done

echo "[init] 执行数据库迁移（幂等）"
dc exec -T backend alembic upgrade head

if [ "$RESET_PASSWORD" = 1 ]; then
  echo "[init] 重置密码（不打印密码）"
  dc exec -T backend python -m app.scripts.reset_password --reset-password
else
  echo "[init] 初始化管理员（已存在则 no-op）"
  dc exec -T backend python -m app.scripts.init_user
fi

if [ "$DEMO" = 1 ]; then
  echo "[init] 写入虚构示例数据（幂等）"
  dc exec -T backend python -m app.scripts.seed_demo
fi

cat <<'EOF'
[init] 下一步：
  1. 使用 ADMIN_EMAIL 与 ADMIN_PASSWORD 对应的邮箱和密码登录（所有人均为邮箱 + 密码，无需动态码）；
  2. 将 deploy/.env 中的 ADMIN_PASSWORD 清空/删除并保持文件权限 600；
  3. 运行 bash deploy/smoke.sh 验证首页、/api/v1/health 与无状态认证检查。
[重置密码] bash deploy/init.sh --reset-password（重置目标用户密码并撤销其全部会话，不改动其他数据；密码不打印）
[说明] --reset-totp 已移除，TOTP 动态码不再需要；旧 .secrets 中 totp-qr.png / totp-*.txt 可按下述命令一次性清理：
  find deploy/.secrets -maxdepth 1 -type f \( -name 'totp-qr.png' -o -name 'totp-*.txt' \) -print -delete
EOF
