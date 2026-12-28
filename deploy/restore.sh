#!/usr/bin/env bash
# 从 pg_dump -Fc 备份恢复数据库（需要 --yes 显式确认）
# 默认：恢复后启动 backend/nginx、检查迁移并运行冒烟（适用于恢复到当前版本）。
# --no-start：只停止 backend/nginx 并恢复数据库，不启动服务、不执行迁移/冒烟；
#   用于回滚到旧迁移版本（如 0003 之前）前先恢复匹配的旧备份，再切换代码启动，
#   避免当前 0003 代码自动执行 alembic upgrade head 重放 0003。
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

BACKUP_FILE=""
CONFIRMED=0
NO_START=0
for arg in "$@"; do
  case "$arg" in
    --yes) CONFIRMED=1 ;;
    --no-start) NO_START=1 ;;
    -h|--help)
      echo "用法: bash deploy/restore.sh <backup.dump> --yes [--no-start]"
      exit 0
      ;;
    -*)
      echo "未知参数: $arg" >&2
      echo "用法: bash deploy/restore.sh <backup.dump> --yes [--no-start]" >&2
      exit 2
      ;;
    *)
      if [ -n "$BACKUP_FILE" ]; then
        echo "只能指定一个备份文件" >&2
        exit 2
      fi
      BACKUP_FILE="$arg"
      ;;
  esac
done
if [ -z "$BACKUP_FILE" ] || [ ! -f "$BACKUP_FILE" ] || [ ! -s "$BACKUP_FILE" ]; then
  echo "用法: bash deploy/restore.sh <backup.dump> --yes [--no-start]" >&2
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
if [ "$NO_START" = "1" ]; then
  echo "[restore] 已导入备份；按 --no-start 跳过启动服务、迁移检查与冒烟。"
  echo "[restore] 下一步：切换到与备份迁移版本匹配的代码提交，再执行 docker compose --env-file .env up -d --build 并验证健康。"
  exit 0
fi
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
