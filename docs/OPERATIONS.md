# 运维说明（OPERATIONS）

本文覆盖部署、端口/安全组、TLS/HTTP 模式、多用户账号与管理员初始化/TOTP 重置、SMTP/飞书/webhook、备份恢复、主密钥生命周期、迁移与回滚限制、日志/健康检查与故障排查。

## 1. 架构与端口

- 三容器：`db`（PostgreSQL 16，仅内部网络，无宿主端口）、`backend`（FastAPI 8000，仅内部网络）、`nginx`（Vue SPA + `/api/v1` 反代，容器内监听 8443：TLS 模式使用 HTTPS，`TLS_MODE=none` 使用 HTTP）。
- 仅 `nginx` 发布宿主端口：`${PUBLIC_PORT:-18080}:8443`。访问地址默认 `https://<PUBLIC_HOST>:${PUBLIC_PORT}`；当 `TLS_MODE=none` 时为 `http://<PUBLIC_HOST>:${PUBLIC_PORT}`。
- 云安全组/防火墙只放行 `${PUBLIC_PORT}/TCP`（默认 18080）到公网；SSH 最小化来源；不要把 5432/8000 暴露到公网。
- 自签名证书模式下浏览器首次访问会出现证书告警，确认继续后使用。Cookie 的 `Secure` 标志由 `PUBLIC_URL` 协议推导：`https://` 时设置，`http://` 且 `TLS_MODE=none` 时不设置。明文 HTTP 部署需自行评估链路风险并限制网络暴露。

## 2. 首次部署

1. 目标机确认：`docker --version`、`docker compose version`、`docker ps` 可用；镜像/依赖源网络可达。
2. 取得仓库并进入 `deploy/`：
   ```bash
   cp .env.example .env
   bash gen_secrets.sh
   chmod 600 .env
   ```
3. 编辑 `.env`：
   - `PUBLIC_HOST` = 实际公网 IP 或域名；
   - `PUBLIC_PORT`（默认 18080）与 `PUBLIC_URL` 保持一致；
   - 默认 HTTPS：`TLS_MODE=selfsigned`（或 `provided`），`PUBLIC_URL` 留空或 `https://${PUBLIC_HOST}:${PUBLIC_PORT}`；
   - 明文 HTTP 部署：`TLS_MODE=none` 且 `PUBLIC_URL=http://${PUBLIC_HOST}:${PUBLIC_PORT}`（`deploy.sh` 仅在该模式下允许 `http://`，默认仍为 HTTPS）；
   - `ADMIN_EMAIL`、首次初始化用 `ADMIN_PASSWORD`（12–512 位、非空白、不含 `change-me` 占位符）；
   - 可选：`SMTP_*`、`FEISHU_WEBHOOK_*`、`WEBHOOK_*`（真实凭据只写 `.env`，不提交仓库、不打印）；注册/改密限速有内置默认值，无需新增必填项。
4. `bash deploy.sh --dry-run` 检查（无副作用），再 `bash deploy.sh`（会 `git fetch` 并 reset 到 `origin/${BRANCH}`，默认 `main`；本地修改会被覆盖）。
5. `bash init.sh`（可选 `--demo`）→ 扫描 `deploy/.secrets/totp-qr.png` 绑定管理员认证器 → 删除 `deploy/.secrets/` 中的一次性 QR/URI 文件 → 清空 `.env` 中的 `ADMIN_PASSWORD`（保持 600）。`init_user`/`seed_demo` 按 `ADMIN_EMAIL` 定位管理员，不再以“表里第一个用户”为目标；已存在普通注册用户不影响管理员初始化。
6. `bash smoke.sh` 验证首页、`/api/v1/health`（`db: ok`）与无状态认证/注册检查：未登录 `GET /api/v1/auth/me` 与 `GET /api/v1/brands` 返回 401；`POST /api/v1/auth/register` 非法请求体返回 422 `VALIDATION_ERROR`（不创建账号、无副作用）。脚本默认协议按 `.env` 的 `TLS_MODE`/`PUBLIC_URL` 选择（`TLS_MODE=none` 或 `PUBLIC_URL=http://...` 用 http，否则 https；自签名默认 `-k`，`SMOKE_INSECURE=0` 校验证书）；`SMOKE_URLS` 仍可显式覆盖。
7. 外网陌生设备/非家庭网络访问 `http(s)://<PUBLIC_HOST>:<PUBLIC_PORT>/`，管理员完成密码 + TOTP 登录验收；在登录页点击「注册」创建测试账号并验证其看不到管理员数据。

### 替换可信证书

- 将证书/私钥放到 `deploy/certs/`（或挂载路径），`.env` 设置 `TLS_MODE=provided`、`TLS_CERT_PATH`、`TLS_KEY_PATH`（容器内路径），`TLS_HSTS=true`（仅可信证书后建议开启），重启 nginx 容器。
- 修改端口时同步 `.env`（`PUBLIC_PORT`/`PUBLIC_URL`）、安全组/防火墙、证书 SAN（删除 `deploy/certs/` 让 nginx 重新生成或重新申请）并重新执行 `deploy.sh`。

## 3. 状态、日志与健康检查

```bash
cd /opt/personal_management_system/repo/deploy
docker compose ps
docker compose logs --tail=200 backend
docker compose logs --tail=200 nginx
# HTTPS（自签名用 -k）；HTTP 模式去掉 -k 并使用 http://
curl -k https://127.0.0.1:18080/api/v1/health
bash smoke.sh
```

- 后端日志为 JSON，仅含请求方法/路径（不含查询串）、状态、耗时、request_id、user_id、error_code；不记录请求体/Cookie/凭据。
- Nginx 访问日志记录方法、`$uri`（不含 `$args`）、状态、字节数、耗时、request_id、User-Agent；不记录 Cookie/Referer。
- 审计事件存于数据库 `audit_events`（首版不提供网页查询页），包含登录/步骤升级/保险库操作/导出/提醒测试重试/重置/主密钥轮换等元数据，不含密钥或明文。
- 提醒失败排查：登录后在“通知与提醒 → 提醒记录”查看状态、尝试次数与安全错误摘要；仅 `failed` 可手动重试。

## 4. 多用户账号、初始化、TOTP 与密码

- **自助注册**：登录页「注册」→ `/register`，邮箱 + 密码（12–512 位、非纯空白、不含 `change-me`）；注册限速默认同 `(IP,邮箱)` 15 分钟 5 次、同 IP 20 次；不验证邮箱归属（首版边界）。注册后账号无 TOTP，凭密码直接登录。
- **修改密码**：登录后在「设置 → 修改密码」自助完成；成功后旧密码失效、新密码可登录、除当前会话外其它会话立即失效、未消费 MFA challenge 作废；当前会话保持登录，清空步骤升级授权。
- **管理员初始化（幂等）**：`bash init.sh` → 调用 `python -m app.scripts.init_user`；按 `ADMIN_EMAIL`（大小写不敏感）定位管理员，不存在则创建并生成 TOTP，已存在且无重置参数为 no-op。
- **示例数据（仅虚构）**：`bash init.sh --demo` → `seed_demo` 只写入 `ADMIN_EMAIL` 对应管理员的数据空间，可重复运行不重复插入。
- **丢失管理员 TOTP 设备**：
  ```bash
  bash init.sh --reset-totp
  # 或：docker compose exec backend python -m app.scripts.reset_totp --email <ADMIN_EMAIL>
  ```
  生成新 QR 到 `deploy/.secrets/`，只撤销目标用户会话并作废其未消费 MFA challenge；扫码后删除一次性文件。日志/输出不打印种子。
- **重置密码**：在 `.env` 写入新的 `ADMIN_PASSWORD`（12–512 位、非空白、不含 `change-me`）后执行
  `bash init.sh --reset-password` 或 `docker compose exec backend python -m app.scripts.reset_totp --reset-password`，完成后清空 `.env` 中密码；同样撤销目标用户会话并作废 challenge。
- 系统不提供网页端 TOTP 重置/查看 TOTP 种子接口；TOTP 仍由运维脚本管理，新用户不提供 TOTP 绑定/解绑。

## 5. 提醒渠道配置

渠道配置来自 `deploy/.env`，修改后需重启 backend 容器生效：
```bash
docker compose up -d backend   # 在 deploy/ 目录
```

- **SMTP**：`SMTP_HOST`（空=未配置）、`SMTP_PORT`（默认 587）、`SMTP_USER`、`SMTP_PASSWORD`、`SMTP_FROM`、`SMTP_TLS_MODE`（`starttls`/`ssl`/`none`，默认 starttls）、`SMTP_VERIFY_CERTS`、`SMTP_TIMEOUT_SECONDS`。兼容旧 `SMTP_TLS`（false→none；true 且端口 465→ssl，否则 starttls）。
- **飞书自定义机器人**：`FEISHU_WEBHOOK_URL`、`FEISHU_WEBHOOK_SECRET`（可选签名）、`FEISHU_TIMEOUT_SECONDS`。
- **通用 webhook**：`WEBHOOK_URL`、`WEBHOOK_SECRET`（可选，HMAC-SHA256 签名：`X-PMS-Timestamp` 与 `X-PMS-Signature: sha256=...`）、`WEBHOOK_TIMEOUT_SECONDS`。
- 在“设置”页只显示“已配置/未配置”，不会显示主机/用户名/URL/secret；未配置渠道不可启用（409 `CHANNEL_NOT_CONFIGURED`）；设置页“发送测试邮件/消息”立即发送测试消息（不进入重试队列，5 次/分钟限速），失败返回安全错误摘要。
- 排障：检查端口/STARTTLS/TLS 模式、发件人/授权码、飞书机器人是否启用签名或关键词、webhook 是否 2xx/是否禁止重定向、超时与 429。不要把真实凭据贴到工单/日志。
- 提醒投递语义为“至少一次”：超时重试可能重复；失败按退避序列重试至上限后变为 `failed`，仅 `failed` 可手动重试。

## 6. 备份与恢复

```bash
# 手动备份（默认输出 /opt/personal_management_system/backups/pms-<UTC>.dump，600）
bash deploy/backup.sh

# cron 示例（每日 03:17，日志脱敏无密钥）
17 3 * * * cd /opt/personal_management_system/repo && bash deploy/backup.sh >> /var/log/pms-backup.log 2>&1
```

- 备份含业务数据、密码哈希、TOTP 密文、保险库密文；**不含主密钥**，也不含 SMTP/飞书/webhook 凭据。
- 备份目录 700、文件 600；默认保留 `BACKUP_RETENTION_DAYS=14` 天。建议额外保存离线/加密副本。
- 恢复（必须 `--yes`，会重建数据库并停止 backend/nginx）：
  ```bash
  bash deploy/restore.sh /opt/personal_management_system/backups/pms-YYYYMMDDTHHMMSSZ.dump --yes
  bash deploy/smoke.sh
  ```
- **恢复条件**：必须使用与备份时匹配的 `VAULT_MASTER_KEY` / `VAULT_MASTER_KEY_VERSION`（以及轮换前的旧密钥，如果需要读旧备份）。密钥版本不匹配时保险库/TOTP 解密会失败（`VAULT_KEY_UNAVAILABLE`/`VAULT_DECRYPT_FAILED`），不会静默丢数据。
- 恢复后验证：管理员密码+TOTP 登录、保险库条目 reveal、业务记录数量抽查。备份不用于 JSON 导出文件恢复（JSON 导出仅用于查看/迁移个人数据）。

## 7. 主密钥生成、轮换、备份与丢失

- **生成**：`bash deploy/gen_secrets.sh`（Python `secrets` 生成：数据库密码/`APP_SECRET_KEY` 为 hex，`VAULT_MASTER_KEY` 为 32 字节 base64）；`VAULT_MASTER_KEY` 接受 32 字节 base64 或 64 位 hex；缺失/非法/占位符时后端拒绝启动（fail closed）。`VAULT_MASTER_KEY_VERSION` 默认 1。
- **备份**：生成后立即把 `VAULT_MASTER_KEY` 与版本号离线保存（密码管理器/密封介质），**不要与数据库备份放在同一目录或 Git**。丢失主密钥将永久无法解密保险库与 TOTP 种子。
- **轮换（零数据丢失）**：
  1. 生成新主密钥 K2，确定新版本 N+1；
  2. 在 `deploy/.env` 设置 `VAULT_MASTER_KEY=K2`、`VAULT_MASTER_KEY_VERSION=N+1`、`VAULT_MASTER_KEY_PREVIOUS=K1`、`VAULT_MASTER_KEY_PREVIOUS_VERSION=N`，重启 backend；
  3. 运行 `docker compose exec -T backend python -m app.scripts.rotate_master_key`（分批事务重包 DEK 并重加密 TOTP 种子，只输出计数，不输出密钥/明文；可中断续跑，幂等）；
  4. 验证：`bash deploy/smoke.sh`、登录+TOTP、设置页查看主密钥版本/保险库条目、抽检 reveal；可运行 `rotate_master_key --verify`；
  5. 移除 `VAULT_MASTER_KEY_PREVIOUS` / `VAULT_MASTER_KEY_PREVIOUS_VERSION` 并重启 backend；旧备份仍需要保留 K1 离线副本才能恢复。
- **轮换失败**：保留旧密钥配置，排查后重新运行脚本；未验证全部成功前不要删除 K1。
- **`gen_secrets.sh --force` 注意**：已有真实密钥时默认拒绝覆盖，需显式设置 `GEN_SECRETS_FORCE_CONFIRM=yes`；确认后会自动把旧主密钥保留为 `VAULT_MASTER_KEY_PREVIOUS` 并递增版本（仍需按上述步骤运行 `rotate_master_key` 后才能移除旧密钥）；`POSTGRES_PASSWORD` 默认保留，不会在未改库内角色密码时静默覆盖（确需修改时先 `ALTER USER` 或重建数据卷，再设置 `GEN_SECRETS_CHANGE_POSTGRES_PASSWORD=yes`）。执行前务必备份 `.env` 与数据库，详见 `deploy/README.md`。
- **丢失主密钥**：保险库密文与 TOTP 种子不可恢复；TOTP 丢失可使用 `reset_totp` 重新生成（无需旧主密钥，但会撤销会话），保险库密文丢失不可恢复。

## 8. 数据库迁移与回滚限制

- **升级前必须先备份**：`bash deploy/backup.sh`，并离线保存与备份匹配的 `VAULT_MASTER_KEY` / 版本号。
- `backend` 容器入口执行 `alembic upgrade head`；失败则容器退出不启动服务。
- `backend/alembic/versions/0001_initial.py` 已冻结为旧单用户 schema 快照（23 张表、约束/索引与 `pg_trgm`）；`0002_multi_user.py` 增量创建 `registration_attempts`、为 11 张表增加 `user_id` 并在单事务内回填旧数据、重建按用户唯一约束/主键/索引。旧库恰有 1 个用户时全部旧数据归属该管理员；0 用户且旧表非空或多用户旧库会中止迁移（fail closed），避免错误归属。
- 迁移不修改 `users` 行、密码哈希、TOTP 密文/nonce/version、保险库密文/DEK/nonce 或既有提醒/通知/设置值；管理员用户 ID 不变，保险库/TOTP AAD 继续有效。
- `rollback.sh` 只回退代码并重建容器，**不回滚数据库迁移/数据**。升级到多用户 schema 后旧代码不兼容新 schema，回滚代码前必须先停机并用 `restore.sh` 恢复升级前的数据库备份；`0002` 的 `alembic downgrade` 仅用于开发/测试，多用户数据降级会丢失归属信息。
- `.current_commit` 记录最近一次部署提交；健康接口与设置页显示版本/commit（非敏感）。

## 9. 安全边界与故障排查

- **单机/多用户**：无高可用；服务器 root/容器控制权被攻破时攻击者可读取环境变量中的主密钥并解密全部用户保险库；当前无 HSM/KMS。最小暴露、非 root 容器、不挂载 Docker socket。
- **NTP**：TOTP 依赖服务器时钟，确保 NTP 正常；建议定期 `timedatectl`/`chronyc tracking` 检查。容器时区 `TZ=UTC`，业务时区在用户设置中配置（默认 `Asia/Shanghai`）。
- **自签名 TLS**：首次浏览器告警属预期；`smoke.sh` 默认 `-k`。替换可信证书后开启 HSTS。
- **无需第三方资源**：前端不加载第三方 CDN/统计/字体/错误上报。
- 健康检查 `curl -k https://127.0.0.1:18080/api/v1/health`（HTTP 模式用 `http://` 且不加 `-k`）返回 `db: ok`；若 `503` 检查 db 容器与卷；若 nginx 502 检查 backend 日志与健康状态；若登录/注册/改密 429 等待 `Retry-After` 秒；若保险库解密失败检查主密钥版本与是否轮换完成；若 `smoke.sh` 401/422 检查失败确认服务已升级到多用户版本且未登录保护生效。
- 日志/审计保留：Docker 日志轮转（10m×3）；登录尝试默认保留 30 天、审计事件按需保留；提醒记录保留建议 ≥90 天（首版不自动清理终态记录）。
