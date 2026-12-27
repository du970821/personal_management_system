# 个人管理系统（Personal Management System）

前后端分离的多用户个人管理系统：

- **前端**：Vue 3 + TypeScript + Element Plus + Vite + Pinia + Vue Router（`frontend/`，构建产物由 Nginx 托管）
- **后端**：Python 3.12 + FastAPI + SQLAlchemy 2 + Alembic + Pydantic v2 + psycopg 3（`backend/`）
- **数据库**：PostgreSQL 16（仅内部网络，启用 `pg_trgm`）
- **部署**：Docker Compose 三服务 `db` + `backend` + `nginx`，仅暴露一个公网端口（默认 18080）；支持 HTTPS（默认自签名）或 `TLS_MODE=none` 明文 HTTP
- **功能范围**：邮箱密码自助注册、登录后自助修改密码、多用户数据隔离（品牌/购买/愿望单/订阅续费/资产/证件/保险/保险库/待办/标签/收藏/搜索/仪表盘/导出/通知/提醒调度均按当前账号隔离）、TOTP 管理员兼容、AES-256-GCM 信封加密保险库、站内/邮件/飞书/webhook 提醒与失败重试、JSON 导出、备份恢复、CSRF、限速、会话撤销

> 需求规格与设计方案见上游产物（`requirement.md`、`design.md`）；本仓库不包含任何真实凭据、主密钥、TOTP 种子或 SMTP/飞书/webhook 密钥。

## 账号与登录

- **注册**：登录页提供「注册」入口（`/register`）。使用邮箱 + 密码注册，**仅校验邮箱格式，不做邮箱归属验证**；注册成功后不自动登录、不设置会话 Cookie，跳回登录页预填邮箱并由用户输入密码登录。
- **密码规则**：长度 12–512 个 Unicode 字符，不能全为空白，不能包含 `change-me` 占位符（大小写不敏感）；使用 Argon2id（64 MiB、t=3、p=4）哈希存储。
- **登录**：新注册账号（`totp_enabled=false`）仅凭密码登录；现有管理员（`totp_enabled=true`，如 `admin@pms.local`）仍走「密码 + 6 位 TOTP」两步登录，原账号、数据、TOTP 绑定、保险库密文与提醒数据在迁移后保持不变。
- **修改密码**：登录后在「设置 → 修改密码」输入当前密码、新密码和确认密码。成功后旧密码立即失效、新密码可登录，当前会话保持登录，该用户其它会话全部失效（被踢下线），未消费的 MFA challenge 作废且当前会话步骤升级授权清空。
- **注册限速**：默认 15 分钟窗口，同 `(IP, 邮箱)` 5 次、同 IP 20 次，持久化到数据库；可通过可选环境变量 `REGISTER_WINDOW_MINUTES` / `REGISTER_MAX_ATTEMPTS_PER_EMAIL` / `REGISTER_MAX_ATTEMPTS_PER_IP` 覆盖（无需新增必填配置）。修改密码失败限速：同用户 15 分钟 5 次当前密码错误（可选 `CHANGE_PASSWORD_WINDOW_MINUTES` / `CHANGE_PASSWORD_MAX_FAILURES`）。
- **数据隔离**：所有业务接口的归属用户只来自服务端会话；跨用户访问不存在或他人资源统一返回 `404 NOT_FOUND`。不同用户可拥有同名品牌/标签，同一用户内重名返回 `409 CONFLICT`。
- **管理员初始化**：`init_user` / `seed_demo` 按 `ADMIN_EMAIL` 定位管理员，不再使用“表里第一个用户”；即使已存在普通注册用户也能正确创建/定位管理员。

## 目录

```text
backend/     FastAPI 应用、Alembic 迁移（0001 冻结基线 + 0002 多用户）、运维脚本、pytest 测试
frontend/    Vue 3 应用、Vitest 单元测试、Playwright E2E
deploy/      Docker Compose、Nginx TLS/HTTP 入口、发布/初始化/备份/恢复/回滚脚本
docs/        运维说明（OPERATIONS.md）与安全说明（SECURITY.md）
```

## 本地开发

### 后端

```bash
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
export DATABASE_URL="postgresql+psycopg://pms:pms@127.0.0.1:5432/pms"
export APP_SECRET_KEY="$(openssl rand -hex 32)"
export VAULT_MASTER_KEY="$(openssl rand -base64 32 | tr -d '\n')"
export PUBLIC_HOST=127.0.0.1 PUBLIC_PORT=18080
export PUBLIC_URL=http://localhost:5173   # 本地 Vite 开发地址；写操作 Origin/CSRF 校验以此为准
export TRUSTED_HOSTS=127.0.0.1,localhost
export ADMIN_EMAIL=owner@example.invalid ADMIN_PASSWORD='<a-strong-12+-char-password>'
export SECRETS_DIR=/tmp/pms-secrets
alembic upgrade head
python -m app.scripts.init_user
python -m app.scripts.seed_demo
uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

### 前端

```bash
cd frontend
npm ci
npm run dev      # 开发代理 /api/v1 -> http://127.0.0.1:8000
```

> 本地开发通过 `http://localhost:5173` 访问，后端需设置 `PUBLIC_URL=http://localhost:5173`（否则写请求会被同源/Origin 校验拒绝）。Cookie 的 `Secure` 标志由 `PUBLIC_URL` 协议自动推导：HTTPS 下设置，`http://` 下不设置。

## 测试与构建命令

```bash
# 后端（需要 PostgreSQL 16 测试库，通过 DATABASE_URL 指定；不使用 SQLite 替代）
cd backend && pytest -q

# 前端
cd frontend
npm run lint
npm run type-check
npm run test:unit
npm run build
```

后端测试使用真实 PostgreSQL 16 与 `alembic upgrade head`，覆盖注册、登录、改密、step-up、限速、迁移回填、多用户隔离矩阵、提醒调度与运维脚本回归。前端 Vitest 覆盖 auth store、登录/注册页、设置页改密、StepUpDialog 与路由守卫；Playwright E2E 针对已部署环境运行（环境变量见 `frontend/tests/e2e/README.md`）。

## 部署（详见 deploy/README.md 与 docs/OPERATIONS.md）

```bash
cd deploy
cp .env.example .env
bash gen_secrets.sh
# 编辑 .env：填写 PUBLIC_HOST、ADMIN_EMAIL（以及可选 SMTP/飞书/webhook）
# HTTP 明文部署：TLS_MODE=none 且 PUBLIC_URL=http://<PUBLIC_HOST>:<PUBLIC_PORT>
bash deploy.sh --dry-run
bash deploy.sh
bash init.sh --demo     # 首次；扫描 deploy/.secrets/totp-qr.png 后删除该目录旧文件
bash smoke.sh
```

访问地址：`https://<PUBLIC_HOST>:<PUBLIC_PORT>`（默认 18080，默认自签名 TLS）或 `http://<PUBLIC_HOST>:<PUBLIC_PORT>`（`TLS_MODE=none`）。仅开放该端口到公网；数据库/后端端口不对外。

## 升级、迁移与回滚

- 升级前先执行 `bash deploy/backup.sh` 做数据库备份，并离线备份 `VAULT_MASTER_KEY` 与版本号。
- 容器启动自动执行 `alembic upgrade head`：旧单用户库（恰好 1 个用户）会把现有 11 张业务/标签/收藏表回填给该管理员，不改用户 ID、密码哈希、TOTP 密文、保险库密文/DEK/nonce；0 用户且旧表非空或多用户旧库会 fail closed 中止迁移。
- `deploy/rollback.sh` 只回退代码并重建容器，不回滚数据库；升级到多用户 schema 后若需回退代码，必须同时恢复升级前的数据库备份。迁移降级仅用于开发/测试，且多用户降级会丢失归属信息。
- 现有部署契约不变：`deploy/deploy.sh`、`deploy/smoke.sh`、`deploy/rollback.sh` 调用参数/环境变量名/端口/服务拓扑保持；`deploy/.env.example` 未新增必填项。

## 运维与安全要点

- 主密钥 `VAULT_MASTER_KEY` 必须与数据库备份分开离线保存；丢失后保险库密文与 TOTP 种子永久不可恢复。
- 数据库备份 `deploy/backup.sh` 不包含主密钥；恢复 `deploy/restore.sh <backup> --yes` 需使用匹配的主密钥版本。
- 新用户无 TOTP，登录为密码单因子；保险库等敏感操作通过密码 step-up 保护。管理员继续使用密码 + TOTP。
- 注册不验证邮箱归属；通过限速、强密码、审计与后续可扩展验证缓解，详见 `docs/SECURITY.md`。
- SMTP/飞书/webhook 凭据是部署级全局配置；多用户同时启用同一外部渠道时消息发送到该部署配置的目标地址，但站内通知、提醒作业与 API 数据仍按用户隔离。
- 日志/导出/通知不含明文密钥；保险库密钥仅步骤升级后按需 reveal、响应 `Cache-Control: no-store`、前端 30 秒自动隐藏。
- 运维脚本（`init.sh` / `reset_totp`）仍可重置密码/TOTP；重置会撤销目标用户会话并作废其未消费 MFA challenge。

完整运维步骤见 [docs/OPERATIONS.md](docs/OPERATIONS.md)，安全边界见 [docs/SECURITY.md](docs/SECURITY.md)。
