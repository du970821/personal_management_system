# 个人管理系统（Personal Management System）

前后端分离的多用户个人管理系统：

- **前端**：Vue 3 + TypeScript + Element Plus + Vite + Pinia + Vue Router（`frontend/`，构建产物由 Nginx 托管）
- **后端**：Python 3.12 + FastAPI + SQLAlchemy 2 + Alembic + Pydantic v2 + psycopg 3（`backend/`）
- **数据库**：PostgreSQL 16（仅内部网络，启用 `pg_trgm`）
- **部署**：Docker Compose 三服务 `db` + `backend` + `nginx`，仅暴露一个公网端口（默认 18080）；支持 HTTPS（默认自签名）或 `TLS_MODE=none` 明文 HTTP
- **功能范围**：邮箱密码自助注册并自动登录、账号密码登录（所有用户统一，无需 TOTP）、登录后自助修改密码、多用户数据隔离（品牌/购买/愿望单/订阅续费/资产/证件/保险/保险库/待办/标签/收藏/搜索/仪表盘/导出/通知/提醒调度均按当前账号隔离）、AES-256-GCM 信封加密保险库（当前密码复验）、站内/邮件/飞书/webhook 提醒与失败重试、JSON 导出、备份恢复、CSRF、限速、会话撤销、统一响应式界面

> 需求规格与设计方案见上游产物（`requirement.md`、`design.md`）；本仓库不包含任何真实凭据或主密钥。动态验证码（TOTP）已按需求移除，旧 `totp-qr.png` / `totp-*.txt` 文件可按下文一次性清理。

## 账号与登录

- **注册**：登录页提供「注册」入口（`/register`）。使用邮箱 + 密码注册，**仅校验邮箱格式，不做邮箱归属验证**；成功返回 `201` 与 `AuthSession`，同时设置 `pms_session` / `pms_csrf` Cookie 并直接进入系统，不再展示二维码或恢复码。
- **密码规则**：长度 12–512 个 Unicode 字符，不能全为空白，不能包含 `change-me` 占位符（大小写不敏感）；使用 Argon2id（64 MiB、t=3、p=4）哈希存储。
- **登录**：所有用户（新注册用户、既有普通用户、原管理员 `admin@pms.local` 等）统一使用邮箱 + 密码一次登录；不需要动态码、无需重新绑定或初始化。旧 TOTP 验证器不再被接受。
- **修改密码**：登录后在「设置 → 修改密码」输入当前密码、新密码和确认密码，不需要动态码。成功后旧密码立即失效、新密码可登录，当前会话保持登录，该用户其它会话全部失效，当前会话步骤升级授权清空。
- **注册限速**：默认 15 分钟窗口，同 `(IP, 邮箱)` 5 次、同 IP 20 次，持久化到数据库；可通过可选环境变量 `REGISTER_WINDOW_MINUTES` / `REGISTER_MAX_ATTEMPTS_PER_EMAIL` / `REGISTER_MAX_ATTEMPTS_PER_IP` 覆盖（无需新增必填配置）。修改密码失败限速：同用户 15 分钟 5 次当前密码错误（可选 `CHANGE_PASSWORD_WINDOW_MINUTES` / `CHANGE_PASSWORD_MAX_FAILURES`）。
- **步骤升级（step-up）**：保险库的创建、修改密钥/备注、删除、查看/复制需要重新输入**当前密码**（授权当前会话 5 分钟）；错误返回 `400 STEP_UP_FAILED` 且保留登录态，不触发登出。
- **数据隔离**：所有业务接口的归属用户只来自服务端会话；跨用户访问不存在或他人资源统一返回 `404 NOT_FOUND`。不同用户可拥有同名品牌/标签，同一用户内重名返回 `409 CONFLICT`。
- **管理员初始化**：`init_user` / `seed_demo` 按 `ADMIN_EMAIL` 定位管理员，不再使用“表里第一个用户”；即使已存在普通注册用户也能正确创建/定位管理员。

## 目录

```text
backend/     FastAPI 应用、Alembic 迁移（0001 冻结基线 + 0002 多用户 + 0003 移除 TOTP）、运维脚本、pytest 测试
frontend/    Vue 3 应用、统一设计 token/布局与响应式页面、Vitest 单元测试、Playwright E2E
deploy/      Docker Compose、Nginx TLS/HTTP 入口、发布/初始化/备份/恢复/回滚脚本
docs/        运维说明（OPERATIONS.md）与安全说明（SECURITY.md）
```

## 前端文档与主题

前端已升级为明暗双主题（晨光靛蓝 / 夜航墨蓝，`<html data-theme>` + `localStorage["pms.theme"]`，默认跟随系统、挂载前由 `<head>` 内联脚本设置防闪烁）+ 236px 分组侧边导航 + 仪表盘真实接口聚合；主题机制、tokens 维护、Element Plus 映射、CSP hash 维护与仪表盘口径见 [frontend/README.md](frontend/README.md)。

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

后端测试使用真实 PostgreSQL 16 与 `alembic upgrade head`，覆盖注册直登、密码登录、改密、step-up、限速、保险库加密/复验、`0003_remove_totp` 迁移数据保留、多用户隔离矩阵、提醒调度与运维脚本回归。前端 Vitest 覆盖 auth store、登录/注册页、设置页改密、StepUpDialog、剪贴板回退、保险库复制与搜索高亮；Playwright E2E 针对已部署环境运行（环境变量见 `frontend/tests/e2e/README.md`）。

## 部署（详见 deploy/README.md 与 docs/OPERATIONS.md）

```bash
cd deploy
cp .env.example .env
bash gen_secrets.sh
# 编辑 .env：填写 PUBLIC_HOST、ADMIN_EMAIL（以及可选 SMTP/飞书/webhook）
# HTTP 明文部署：TLS_MODE=none 且 PUBLIC_URL=http://<PUBLIC_HOST>:<PUBLIC_PORT>
bash deploy.sh --dry-run
bash deploy.sh
bash init.sh --demo     # 首次：创建/定位管理员并写入演示数据（无需扫码；完成后清空 ADMIN_PASSWORD）
bash smoke.sh
```

访问地址：`https://<PUBLIC_HOST>:<PUBLIC_PORT>`（默认 18080，默认自签名 TLS）或 `http://<PUBLIC_HOST>:<PUBLIC_PORT>`（`TLS_MODE=none`）。仅开放该端口到公网；数据库/后端端口不对外。

## 升级、迁移与回滚

- **升级前先执行 `bash deploy/backup.sh` 做数据库备份，并离线备份 `VAULT_MASTER_KEY` 与版本号。**
- 容器启动自动执行 `alembic upgrade head`：`0002_multi_user` 把旧单用户库业务数据回填给管理员；`0003_remove_totp` 删除 `mfa_challenges` 表与 `users` 的 5 个 TOTP 列，**不修改**用户 ID/邮箱/密码哈希、业务数据、提醒/通知/设置或保险库密文/DEK/nonce。既有管理员无需重新初始化或绑定，直接用原密码登录。
- `0003_remove_totp` 删除的 TOTP 种子不可恢复（旧验证器随之失效，属需求目标）。`alembic downgrade` 仅用于开发/测试，会重建空的 TOTP 列/表但无法恢复种子。
- `deploy/rollback.sh` 只回退代码一个提交（`HEAD~1`）并重建容器，不回滚数据库；回滚到 0003 之前版本须按 `docs/OPERATIONS.md` 第 8 节顺序执行：先用 `deploy/restore.sh <升级前备份> --yes --no-start` 只恢复数据库（不启动 0003 代码、不迁移），再切到目标旧提交并 `docker compose up -d --build`（主密钥版本需匹配），避免恢复后 0003 代码自动启动重放迁移。
- 部署契约不变：`deploy/deploy.sh`、`deploy/smoke.sh`、`deploy/rollback.sh` 调用参数/环境变量名/端口/服务拓扑保持；`deploy/.env.example` 未新增必填项，旧 `.env` 中已移除的 `MFA_CHALLENGE_TTL_SECONDS` / `TOTP_ISSUER` 会被忽略。

## 运维与安全要点

- 主密钥 `VAULT_MASTER_KEY` 仅用于保险库信封加密，必须与数据库备份分开离线保存；丢失后仅保险库密文永久无法恢复，其他业务数据不受影响。
- 数据库备份 `deploy/backup.sh` 不包含主密钥；恢复 `deploy/restore.sh <backup> --yes` 需使用匹配的主密钥版本；仅恢复数据库不启动服务用 `--no-start`。
- 所有用户登录为密码单因子（已接受需求决策）；保险库等敏感操作通过当前密码 step-up 保护，不等价于多因素认证；保留强密码策略、Argon2id、登录/注册/改密/step-up/reveal 限速、会话超时、HttpOnly/CSRF/同源校验。
- 注册不验证邮箱归属；通过限速、强密码、审计与后续可扩展验证缓解，详见 `docs/SECURITY.md`。
- SMTP/飞书/webhook 凭据是部署级全局配置；多用户同时启用同一外部渠道时消息发送到该部署配置的目标地址，但站内通知、提醒作业与 API 数据仍按用户隔离。
- 日志/导出/通知不含明文密钥；保险库密钥仅密码 step-up 后按需 reveal、响应 `Cache-Control: no-store`、前端 30 秒自动隐藏/关闭/切换路由/页面隐藏时清空，HTTP 部署下复制失败时提供可手动选择的明文回退视图。
- 运维脚本：`init_user` 创建/定位管理员（幂等）；`reset_password --email <邮箱>` 仅重置密码并撤销目标用户全部会话、不打印密码；`rotate_master_key` 只重包保险库 DEK 并验证；`--reset-totp` 已移除，传入时明确非零失败并提示“TOTP 已移除”。
- 旧部署 `.secrets` 中遗留的一次性文件可按文件名安全清理（不递归删目录）：
  ```bash
  find deploy/.secrets -maxdepth 1 -type f \( -name 'totp-qr.png' -o -name 'totp-*.txt' \) -print -delete
  ```
  脚本不再读取或生成这些文件。

完整运维步骤见 [docs/OPERATIONS.md](docs/OPERATIONS.md)，安全边界见 [docs/SECURITY.md](docs/SECURITY.md)。
