#!/usr/bin/env bash
# 从 pg_dump -Fc 备份恢复数据库（需要 --yes 显式确认）
# 警告：会重建数据库；恢复后需使用与备份匹配的 VAULT_MASTER_KEY 版本。
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMPOSE_FILE="$SCRIPT_DIR/docker-compose.yml"
ENV_FILE="$SCRIPT_DIR/.env"

env_get() {
  local file="$1" key="$2" fallback="$3" value=""
  if [ -f "$file" ]; then
    value="$(grep -E "^${key}=" "$file" | tail -n 1 | cut -d= -f2- || true)"
    value="${value%$'\r'}"; value="${value#\"}"; value="${value%\"}"; value="${value#\'}"; value="${value%\'}"
  fi
  if [ -z "$value" ]; then value="$fallback"; fi
  printf '%s' "$value"
}

BACKUP_FILE="${1:-}"
CONFIRMED=0
for arg in "$@"; do
  [ "$arg" = "--yes" ] && CONFIRMED=1
done
if [ -z "$BACKUP_FILE" ] || [ ! -f "$BACKUP_FILE" ] || [ ! -s "$BACKUP_FILE" ]; then
  echo "用法: bash deploy/restore.sh <backup.dump> --yes" >&2
  exit 2
fi
if [ "$CONFIRMED" != "1" ]; then
  echo "[restore] 需要显式 --yes 确认；此操作会重建目标数据库。" >&2
  exit 2
fi
command -v docker >/dev/null || { echo "缺少 docker" >&2; exit 2; }
[ -f "$ENV_FILE" ] || { echo "缺少 deploy/.env" >&2; exit 2; }

DB_NAME="$(env_get "$ENV_FILE" POSTGRES_DB pms)"
DB_USER="$(env_get "$ENV_FILE" POSTGRES_USER pms)"
dc() {
  (cd "$SCRIPT_DIR" && docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" "$@")
}

echo "[restore] 停止 backend/nginx"
dc stop backend nginx || true
echo "[restore] 重建数据库结构（不打印数据）"
dc exec -T db psql -U "$DB_USER" -d postgres -v ON_ERROR_STOP=1 \
  -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$DB_NAME' AND pid <> pg_backend_pid();" \
  -c "DROP DATABASE IF EXISTS \"$DB_NAME\";" \
  -c "CREATE DATABASE \"$DB_NAME\" OWNER \"$DB_USER\";"
echo "[restore] 导入备份文件"
dc exec -T db pg_restore -U "$DB_USER" -d "$DB_NAME" --no-owner --exit-on-error < "$BACKUP_FILE"
echo "[restore] 启动服务并检查迁移"
dc up -d db backend nginx
healthy=0
for i in $(seq 1 60); do
  cid="$(dc ps -q backend 2>/dev/null || true)"
  if [ -n "$cid" ]; then
    health="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$cid" 2>/dev/null || echo unknown)"
    if [ "$health" = "healthy" ]; then healthy=1; break; fi
  fi
  sleep 3
done
if [ "$healthy" != "1" ]; then
  echo "[restore] backend 在等待时间内未恢复健康，停止恢复流程；请检查容器日志与数据库备份兼容性" >&2
  exit 1
fi
echo "[restore] 执行迁移检查（幂等）"
dc exec -T backend alembic upgrade head
echo "[restore] 运行冒烟"
bash "$SCRIPT_DIR/smoke.sh"
echo "[restore] 恢复完成；请确认 VAULT_MASTER_KEY(_VERSION) 与备份时一致，并登录/抽查保险库数据。"
