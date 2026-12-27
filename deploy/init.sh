#!/usr/bin/env bash
# 首次初始化：确保容器运行、迁移、创建单用户/TOTP QR、可选示例数据
# 用法：bash deploy/init.sh [--demo] [--reset-totp] [--reset-password]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
COMPOSE_FILE="$SCRIPT_DIR/docker-compose.yml"
ENV_FILE="$SCRIPT_DIR/.env"
DEMO=0
RESET_TOTP=0
RESET_PASSWORD=0
for arg in "$@"; do
  case "$arg" in
    --demo) DEMO=1 ;;
    --reset-totp) RESET_TOTP=1 ;;
    --reset-password) RESET_PASSWORD=1 ;;
    *) echo "未知参数: $arg" >&2; exit 2 ;;
  esac
done

dc() {
  (cd "$SCRIPT_DIR" && docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" "$@")
}

[ -f "$ENV_FILE" ] || { echo "缺少 deploy/.env，请先准备配置并运行 bash deploy/deploy.sh" >&2; exit 2; }
command -v docker >/dev/null || { echo "缺少 docker" >&2; exit 2; }

mkdir -p "$SCRIPT_DIR/.secrets" "$SCRIPT_DIR/certs"
chmod 700 "$SCRIPT_DIR/.secrets" "$SCRIPT_DIR/certs" 2>/dev/null || true
if [ "$(id -u)" = "0" ]; then
  chown -R 10001:10001 "$SCRIPT_DIR/.secrets" 2>/dev/null || true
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

if [ "$RESET_TOTP" = 1 ] || [ "$RESET_PASSWORD" = 1 ]; then
  if [ "$RESET_PASSWORD" = 1 ]; then
    echo "[init] 重置密码（不打印密码）"
    dc exec -T backend python -m app.scripts.reset_totp --reset-password
  fi
  if [ "$RESET_TOTP" = 1 ]; then
    echo "[init] 重置 TOTP（不打印种子）"
    dc exec -T backend python -m app.scripts.reset_totp
    echo "[init] TOTP QR（宿主机路径）：$SCRIPT_DIR/.secrets/totp-qr.png"
  fi
else
  echo "[init] 初始化单用户（已存在则 no-op）"
  dc exec -T backend python -m app.scripts.init_user
  if [ -f "$SCRIPT_DIR/.secrets/totp-qr.png" ]; then
    echo "[init] TOTP QR（宿主机路径）：$SCRIPT_DIR/.secrets/totp-qr.png"
    echo "[init] TOTP URI 一次性文件目录：$SCRIPT_DIR/.secrets/（扫码绑定后请删除）"
  fi
fi

if [ "$DEMO" = 1 ]; then
  echo "[init] 写入虚构示例数据（幂等）"
  dc exec -T backend python -m app.scripts.seed_demo
fi

cat <<'EOF'
[init] 下一步：
  1. 用认证器扫描 deploy/.secrets/totp-qr.png 完成 TOTP 绑定；
  2. 删除 deploy/.secrets/ 中一次性 QR/URI 文件；
  3. 将 deploy/.env 中的 ADMIN_PASSWORD 清空/删除并保持文件权限 600；
  4. 运行 bash deploy/smoke.sh 验证首页与 /api/v1/health。
[TOTP 丢失恢复] bash deploy/init.sh --reset-totp
EOF
