#!/usr/bin/env bash
# 回滚到上一提交（HEAD~1）并重建容器
# 注意：本脚本只回退代码一个提交并重建容器，不会回滚数据库迁移/数据。
# 涉及不兼容迁移（如 0003_remove_totp 删除 TOTP 列/表）的回滚不能直接使用本脚本直达：
# 需按 docs/OPERATIONS.md 第 8 节先执行
#   bash deploy/restore.sh <升级前备份.dump> --yes --no-start
# 再 git reset --hard <目标旧提交 SHA> 并 docker compose --env-file .env up -d --build，
# 让旧代码在已恢复的旧迁移版本数据库上启动（避免 0003 代码先启动重放迁移）；
# 同时离线保存与备份匹配的 VAULT_MASTER_KEY 版本。
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/personal_management_system}"
REPO_DIR="$APP_DIR/repo"
COMPOSE_FILE="$REPO_DIR/deploy/docker-compose.yml"
ENV_FILE="$REPO_DIR/deploy/.env"

env_get() {
  local file="$1" key="$2" fallback="$3" value=""
  if [ -f "$file" ]; then
    value="$(grep -E "^${key}=" "$file" | tail -n 1 | cut -d= -f2- || true)"
    value="${value%$'\r'}"; value="${value#\"}"; value="${value%\"}"; value="${value#\'}"; value="${value%\'}"
  fi
  if [ -z "$value" ]; then value="$fallback"; fi
  printf '%s' "$value"
}

PUBLIC_HOST_VAL="$(env_get "$ENV_FILE" PUBLIC_HOST "")"
PUBLIC_PORT_VAL="$(env_get "$ENV_FILE" PUBLIC_PORT 18080)"
TLS_MODE_VAL="$(env_get "$ENV_FILE" TLS_MODE selfsigned)"
if [ "$TLS_MODE_VAL" = "none" ]; then
  DEFAULT_SCHEME="http"
else
  DEFAULT_SCHEME="https"
fi
PUBLIC_URL_VAL="$(env_get "$ENV_FILE" PUBLIC_URL "${DEFAULT_SCHEME}://${PUBLIC_HOST_VAL}:${PUBLIC_PORT_VAL}")"

if [ ! -d "$REPO_DIR/.git" ]; then
  echo "[rollback] 未找到仓库目录 $REPO_DIR" >&2
  exit 2
fi
if ! git -C "$REPO_DIR" rev-parse HEAD~1 >/dev/null 2>&1; then
  echo "[rollback] 没有上一提交可回滚" >&2
  exit 2
fi

PREV="$(git -C "$REPO_DIR" rev-parse HEAD~1)"
echo "[rollback] 警告：仅回退代码并重建容器，数据库迁移与数据不会自动回滚；必要时请恢复匹配的数据库备份。"
echo "[rollback] 代码回滚到 $PREV"
git -C "$REPO_DIR" reset --hard "$PREV"
export GIT_COMMIT="$(git -C "$REPO_DIR" rev-parse --short HEAD)"
cd "$REPO_DIR/deploy"
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" up -d --build

wait_healthy() {
  local service="$1" timeout="${2:-180}" waited=0 cid status
  while [ "$waited" -lt "$timeout" ]; do
    cid="$(docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" ps -q "$service" 2>/dev/null || true)"
    if [ -n "$cid" ]; then
      status="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$cid" 2>/dev/null || echo unknown)"
      if [ "$status" = "healthy" ]; then
        echo "[rollback] 服务 $service 健康"
        return 0
      fi
    fi
    sleep 5
    waited=$((waited + 5))
  done
  echo "[rollback] 等待服务 $service 健康超时（${timeout}s）" >&2
  return 1
}

wait_healthy db 120
wait_healthy backend 240
wait_healthy nginx 120
commit="$(git -C "$REPO_DIR" rev-parse --short HEAD)"
printf '%s\n' "$commit" > "$APP_DIR/.current_commit"
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" ps
echo "[rollback] 完成，当前提交 $commit 访问地址：${PUBLIC_URL_VAL}"
