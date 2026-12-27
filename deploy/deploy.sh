#!/usr/bin/env bash
# 个人管理系统发布入口（Docker Compose：postgres + fastapi + nginx 同域前端）
# 用法：bash deploy.sh [--dry-run]
# 保持幂等；失败非零退出且不自动回滚；不打印任何密钥/env 内容。
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/personal_management_system}"
REPO_DIR="$APP_DIR/repo"
COMPOSE_FILE="$REPO_DIR/deploy/docker-compose.yml"
ENV_FILE="$REPO_DIR/deploy/.env"
REPO_URL="${REPO_URL:-https://github.com/du970821/personal_management_system.git}"
BRANCH="${BRANCH:-main}"

DRY_RUN=0
[ "${1:-}" = "--dry-run" ] && DRY_RUN=1
say() { printf '[deploy] %s\n' "$*"; }
run() {
  if [ "$DRY_RUN" = 1 ]; then
    printf '[dry-run] %s\n' "$*"
  else
    "$@"
  fi
}

env_get() {
  local file="$1" key="$2"; shift 2
  local value=""
  if [ -f "$file" ]; then
    value="$(grep -E "^${key}=" "$file" | tail -n 1 | cut -d= -f2- || true)"
    value="${value%$'\r'}"
    value="${value#\"}"; value="${value%\"}"
    value="${value#\'}"; value="${value%\'}"
  fi
  if [ -z "$value" ] && [ "$#" -gt 0 ]; then value="$1"; fi
  printf '%s' "$value"
}

is_placeholder() {
  grep -qiE '(change-me|changeme|replace-me|placeholder)' <<<"$1"
}

command -v docker >/dev/null || { say "缺少 docker"; exit 2; }
if ! docker compose version >/dev/null 2>&1; then
  say "缺少 docker compose v2 插件"; exit 2
fi

# 1. 同步代码（dry-run 不产生任何副作用）
if [ "$DRY_RUN" = 1 ]; then
  say "dry-run：将同步 $REPO_URL 分支 $BRANCH 到 $REPO_DIR"
else
  mkdir -p "$APP_DIR"
  if [ ! -d "$REPO_DIR/.git" ]; then
    say "首次克隆仓库到 $REPO_DIR"
    git clone --branch "$BRANCH" "$REPO_URL" "$REPO_DIR"
  else
    say "更新代码 origin/$BRANCH"
    git -C "$REPO_DIR" fetch --prune origin
    git -C "$REPO_DIR" checkout -q "$BRANCH"
    git -C "$REPO_DIR" reset --hard "origin/$BRANCH"
  fi
fi

# 2. 前置检查
if [ ! -f "$COMPOSE_FILE" ] && [ "$DRY_RUN" = 0 ]; then
  say "仓库里没有 deploy/docker-compose.yml，无法发布"; exit 2
fi
if [ ! -f "$ENV_FILE" ]; then
  if [ "$DRY_RUN" = 1 ]; then
    say "dry-run：deploy/.env 不存在，跳过 .env 必填项校验；正式发布前请先创建"
    cp_skip=1
  else
    say "缺少 deploy/.env：请先执行 cp deploy/.env.example deploy/.env && bash deploy/gen_secrets.sh 并填写 PUBLIC_HOST/ADMIN_EMAIL 等配置"
    exit 2
  fi
fi

COMPOSE_FILE_EFFECTIVE="$COMPOSE_FILE"
if [ "$DRY_RUN" = 1 ] && [ ! -f "$COMPOSE_FILE_EFFECTIVE" ]; then
  COMPOSE_FILE_EFFECTIVE="$REPO_DIR/deploy/docker-compose.yml"
fi
ENV_READ="$ENV_FILE"

# 读取配置（不整体输出 .env）
PUBLIC_HOST_VAL="$(env_get "$ENV_READ" PUBLIC_HOST "")"
PUBLIC_PORT_VAL="$(env_get "$ENV_READ" PUBLIC_PORT "18080")"
PUBLIC_URL_VAL="$(env_get "$ENV_READ" PUBLIC_URL "")"
TLS_MODE_VAL="$(env_get "$ENV_READ" TLS_MODE "selfsigned")"
POSTGRES_PASSWORD_VAL="$(env_get "$ENV_READ" POSTGRES_PASSWORD "")"
APP_SECRET_KEY_VAL="$(env_get "$ENV_READ" APP_SECRET_KEY "")"
VAULT_KEY_VAL="$(env_get "$ENV_READ" VAULT_MASTER_KEY "")"

if [ "$DRY_RUN" = 1 ] && [ ! -f "$ENV_FILE" ]; then
  say "dry-run：跳过 .env 必填项校验（.env 尚不存在）"
else
  [ -n "$PUBLIC_HOST_VAL" ] || { say "PUBLIC_HOST 未配置"; exit 2; }
  is_placeholder "$PUBLIC_HOST_VAL" && { say "PUBLIC_HOST 仍为占位符，请填写实际公网 IP 或域名"; exit 2; }
  [ -n "$PUBLIC_PORT_VAL" ] || PUBLIC_PORT_VAL=18080
  case "$PUBLIC_PORT_VAL" in (*[!0-9]*|'') say "PUBLIC_PORT 不合法"; exit 2;; esac
  if [ "$PUBLIC_PORT_VAL" -lt 1 ] || [ "$PUBLIC_PORT_VAL" -gt 65535 ]; then
    say "PUBLIC_PORT 必须在 1-65535 之间"; exit 2
  fi
  for pair in "POSTGRES_PASSWORD:$POSTGRES_PASSWORD_VAL" "APP_SECRET_KEY:$APP_SECRET_KEY_VAL" "VAULT_MASTER_KEY:$VAULT_KEY_VAL"; do
    name="${pair%%:*}"; val="${pair#*:}"
    if [ -z "$val" ] || is_placeholder "$val"; then
      say "$name 缺失或仍为占位符；请先填写 deploy/.env 或运行 bash deploy/gen_secrets.sh"; exit 2
    fi
  done
  [ "${#APP_SECRET_KEY_VAL}" -ge 32 ] || { say "APP_SECRET_KEY 长度必须 >= 32 字节"; exit 2; }
  if ! [[ "$VAULT_KEY_VAL" =~ ^([0-9a-fA-F]{64}|[A-Za-z0-9+/]{43}=)$ ]]; then
    say "VAULT_MASTER_KEY 格式不合法（需 32 字节 Base64 或 64 位 hex）"; exit 2
  fi
  case "$TLS_MODE_VAL" in
    (none|selfsigned|provided) : ;;
    (*) say "TLS_MODE 取值不合法（仅支持 selfsigned/provided/none）"; exit 2 ;;
  esac
  if [ -n "$PUBLIC_URL_VAL" ]; then
    case "$PUBLIC_URL_VAL" in
      (https://*) : ;;
      (http://*)
        if [ "$TLS_MODE_VAL" != "none" ]; then
          say "只有 TLS_MODE=none 时 PUBLIC_URL 才可以使用 http://"
          exit 2
        fi
        ;;
      (*) say "PUBLIC_URL 必须以 http:// 或 https:// 开头（http 仅允许 TLS_MODE=none）"; exit 2 ;;
    esac
  fi
fi

if [ -z "$PUBLIC_PORT_VAL" ]; then PUBLIC_PORT_VAL=18080; fi
if [ -z "$PUBLIC_URL_VAL" ]; then
  if [ "$TLS_MODE_VAL" = "none" ]; then
    PUBLIC_URL_VAL="http://${PUBLIC_HOST_VAL}:${PUBLIC_PORT_VAL}"
  else
    PUBLIC_URL_VAL="https://${PUBLIC_HOST_VAL}:${PUBLIC_PORT_VAL}"
  fi
fi

# 3. 准备运行目录与权限（仅正式发布）
if [ "$DRY_RUN" = 0 ]; then
  mkdir -p "$REPO_DIR/deploy/certs" "$REPO_DIR/deploy/.secrets"
  chmod 700 "$REPO_DIR/deploy/certs" "$REPO_DIR/deploy/.secrets"
  if [ "$(id -u)" = "0" ]; then
    chown -R 101:101 "$REPO_DIR/deploy/certs" 2>/dev/null || true
    chown -R 10001:10001 "$REPO_DIR/deploy/.secrets" 2>/dev/null || true
  fi
  chmod 600 "$ENV_FILE" 2>/dev/null || true
fi

COMMIT="$(git -C "$REPO_DIR" rev-parse --short HEAD 2>/dev/null || echo unknown)"
if [ "$DRY_RUN" = 1 ] && [ ! -d "$REPO_DIR/.git" ]; then COMMIT="unknown"; fi
export GIT_COMMIT="$COMMIT"

say "开始构建并启动服务（commit=$COMMIT）"
if [ "$DRY_RUN" = 1 ]; then
  printf '[dry-run] docker compose up -d --build (env-file=%s)\n' "$ENV_FILE"
else
  (cd "$REPO_DIR/deploy" && docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" up -d --build)
fi

wait_healthy() {
  local service="$1" timeout="${2:-180}" waited=0 cid status
  while [ "$waited" -lt "$timeout" ]; do
    cid="$(cd "$REPO_DIR/deploy" && docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" ps -q "$service" 2>/dev/null || true)"
    if [ -n "$cid" ]; then
      status="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$cid" 2>/dev/null || echo unknown)"
      if [ "$status" = "healthy" ]; then
        say "服务 $service 健康"
        return 0
      fi
    fi
    sleep 5
    waited=$((waited + 5))
  done
  say "等待服务 $service 健康超时（${timeout}s）"
  return 1
}

if [ "$DRY_RUN" = 0 ]; then
  wait_healthy db 120
  wait_healthy backend 240
  wait_healthy nginx 120
  say "容器状态"
  (cd "$REPO_DIR/deploy" && docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" ps)
  printf '%s\n' "$COMMIT" > "$APP_DIR/.current_commit"
fi

say "发布完成 commit=$COMMIT"
say "访问地址：${PUBLIC_URL_VAL}"
if [ "$DRY_RUN" = 0 ]; then
  say "下一步：首次部署请运行 bash deploy/init.sh，然后运行 bash deploy/smoke.sh"
else
  say "dry-run 完成（未修改文件、未启动容器）"
fi
