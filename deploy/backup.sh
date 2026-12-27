#!/usr/bin/env bash
# 数据库备份：pg_dump -Fc 输出到 BACKUP_DIR，权限 600，目录 700，并清理过期备份
# 注意：备份包含密文/哈希/业务数据，不包含主密钥；主密钥必须单独离线保存。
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

[ -f "$ENV_FILE" ] || { echo "缺少 deploy/.env" >&2; exit 2; }
umask 077
BACKUP_DIR_VAL="${BACKUP_DIR:-$(env_get "$ENV_FILE" BACKUP_DIR /opt/personal_management_system/backups)}"
RETENTION="${BACKUP_RETENTION_DAYS:-$(env_get "$ENV_FILE" BACKUP_RETENTION_DAYS 14)}"
DB_NAME="$(env_get "$ENV_FILE" POSTGRES_DB pms)"
DB_USER="$(env_get "$ENV_FILE" POSTGRES_USER pms)"

mkdir -p "$BACKUP_DIR_VAL"
chmod 700 "$BACKUP_DIR_VAL" 2>/dev/null || true
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="$BACKUP_DIR_VAL/pms-$STAMP.dump"
TMP="$OUT.tmp.$$"
trap 'rm -f "$TMP"' EXIT

echo "[backup] 生成备份 $OUT"
(cd "$SCRIPT_DIR" && docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T db \
  pg_dump -U "$DB_USER" -d "$DB_NAME" -Fc) > "$TMP"
chmod 600 "$TMP"
if [ ! -s "$TMP" ]; then
  echo "[backup] 备份文件为空，失败" >&2
  rm -f "$TMP"
  exit 1
fi
mv "$TMP" "$OUT"
trap - EXIT
echo "[backup] 完成：$OUT（600，非空）"
find "$BACKUP_DIR_VAL" -maxdepth 1 -type f -name 'pms-*.dump' -mtime +"$RETENTION" -print -delete || true
echo "[backup] 已清理超过 ${RETENTION} 天的旧备份；请将主密钥与版本单独离线保存。"
