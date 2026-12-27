# 个人管理系统首版（Personal Management System）

单用户、前后端分离的个人管理系统首版：

- **前端**：Vue 3 + TypeScript + Element Plus + Vite + Pinia + Vue Router（`frontend/`，构建产物由 Nginx 托管）
- **后端**：Python 3.12 + FastAPI + SQLAlchemy 2 + Alembic + Pydantic v2 + psycopg 3（`backend/`）
- **数据库**：PostgreSQL 16（仅内部网络，启用 `pg_trgm`）
- **部署**：Docker Compose 三服务 `db` + `backend` + `nginx`，仅暴露一个 HTTPS 端口（默认 18080），支持 IP 直连（自签名 TLS）
- **功能范围**：衣橱与常买品牌/常穿尺码/购买快照/愿望单、订阅续费、设备保修、证件、保险、密钥保险库（AES-256-GCM 信封加密）、全局搜索、标签、收藏、待办、站内/邮件/飞书/通用 webhook 提醒与失败重试、JSON 导出、备份恢复、密码 + TOTP 认证、CSRF、限速、会话撤销

> 需求规格与设计方案见工作区上游产物（`requirement.md`、`design.md`）；本仓库不包含任何真实凭据、主密钥、TOTP 种子或 SMTP/飞书/webhook 密钥。

## 目录

```text
backend/     FastAPI 应用、Alembic 迁移、运维脚本、pytest 测试
frontend/    Vue 3 应用、Vitest 单元测试、Playwright 配置
deploy/      Docker Compose、Nginx TLS 入口、发布/初始化/备份/恢复/回滚脚本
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

> 本地开发通过 `http://localhost:5173` 访问，后端需设置 `PUBLIC_URL=http://localhost:5173`（否则写请求会被同源/Origin 校验拒绝）。生产环境必须使用 HTTPS 以启用 `Secure` Cookie；本地若浏览器不接受非 HTTPS 的 `Secure` Cookie，可使用 HTTPS 反向代理或仅在本地开发配置中访问 `localhost`。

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

测试使用真实 PostgreSQL 16 与本地假 SMTP/HTTP 服务；真实 SMTP/飞书/webhook 发送与外网陌生设备验收需要在部署环境由用户提供凭据/设备完成，不能以假服务或服务器本机 curl 代替。

## 部署（详见 deploy/README.md 与 docs/OPERATIONS.md）

```bash
cd deploy
cp .env.example .env
bash gen_secrets.sh
# 编辑 .env：填写 PUBLIC_HOST、ADMIN_EMAIL（以及可选 SMTP/飞书/webhook）
bash deploy.sh --dry-run
bash deploy.sh
bash init.sh --demo     # 首次；扫描 deploy/.secrets/totp-qr.png 后删除该目录旧文件
bash smoke.sh
```

访问地址：`https://<PUBLIC_HOST>:<PUBLIC_PORT>`（默认 18080）。首次访问需要确认自签名证书告警。仅开放该端口到公网；数据库/后端端口不对外。

## 运维与安全要点

- 主密钥 `VAULT_MASTER_KEY` 必须与数据库备份分开离线保存；丢失后保险库密文与 TOTP 种子永久不可恢复。
- 数据库备份 `deploy/backup.sh` 不包含主密钥；恢复 `deploy/restore.sh <backup> --yes` 需使用匹配的主密钥版本。
- `deploy/rollback.sh` 只回退代码并重建容器，不回滚数据库迁移/数据；涉及不兼容迁移时先备份并恢复匹配数据库。
- 真实渠道凭据只通过 `deploy/.env` 注入，不提交仓库、不打印日志；测试/演示使用虚构数据。
- 日志/导出/通知不含明文密钥；保险库密钥仅步骤升级后按需 reveal、响应 `Cache-Control: no-store`、前端 30 秒自动隐藏。

完整运维步骤见 [docs/OPERATIONS.md](docs/OPERATIONS.md)，安全边界见 [docs/SECURITY.md](docs/SECURITY.md)。
