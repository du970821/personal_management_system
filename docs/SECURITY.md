# 安全说明（SECURITY）

## 1. 信任边界与假设

- 公网 → Nginx 之间由 TLS 终止（默认自签名或 `TLS_MODE=none` 明文 HTTP）；Nginx 与 FastAPI 在 Docker 内部网络通信；PostgreSQL 仅内部网络不发布宿主端口。
- 系统为**多用户**个人管理系统：每个注册账号只能访问自己的业务数据。归属用户只来自服务端会话（`pms_session`），不接受请求体/查询参数/路径中的任何 `user_id`。
- 主密钥存在于 `backend` 容器环境变量中。**服务器 root/容器控制权被攻破时，攻击者可读取主密钥并解密保险库**；当前无 HSM/KMS/外部密钥托管。
- 数据库备份仅含密文、哈希和业务数据，不含主密钥；主密钥必须单独离线备份。丢失主密钥将永久无法解密保险库密文（其他业务数据不受影响）。
- **所有用户统一使用密码单因子登录**（原管理员 `admin@pms.local` 与既有用户保留用户 ID、密码、业务数据、保险库密文与提醒数据，无需 TOTP 绑定/解绑/重新初始化）。TOTP 运行时代码、接口、前端交互与种子字段已移除；`0003_remove_totp` 删除的种子不可恢复。
- 单机部署，无 HA；进程/容器异常由 Docker `restart: unless-stopped` 拉起。

## 2. 认证、会话与 CSRF

- **注册**：公开端点 `POST /api/v1/auth/register`，字段为邮箱 + 密码（严格模型，未知字段 422）。邮箱 `trim + lower` 后复用 `EMAIL_RE` 且最长 320 字符；密码 12–512 个 Unicode 字符、非纯空白、不含 `change-me`（大小写不敏感）。注册成功返回 `201` 与 `AuthSession`，同一事务内创建用户、默认 `user_settings`、注册尝试/审计与会话，提交成功后设置 `pms_session`/`pms_csrf` Cookie；不生成或展示 TOTP/二维码/恢复码。重复邮箱返回 `409 EMAIL_ALREADY_REGISTERED` 且不建立会话、不设置新 Cookie；并发注册由 `lower(email)` 唯一索引兜底。
- **注册限速（数据库持久化）**：默认 15 分钟窗口，同 `(IP, 邮箱)` 最多 5 次、同 IP 最多 20 次进入注册处理逻辑的尝试（成功 201 与重复 409 均计入；Pydantic 422 与已限速 429 不计入）；超限 `429 RATE_LIMITED` + `Retry-After`。计数存于 `registration_attempts` 表，重启不失效，仅内部风控使用，不通过 API 返回、不进入导出。
- **无邮箱验证**：注册仅校验邮箱格式，不验证邮箱归属；可能被用于注册他人邮箱或滥用。当前通过注册限速、强密码、审计和后续可扩展邮件验证缓解；文档明确该安全边界。
- **密码存储**：所有密码（注册、改密、脚本重置）使用 Argon2id（memory 64 MiB、time 3、parallelism 4）哈希；邮箱不存在时执行虚拟 Argon2 校验降低时序差异；响应/日志/审计/导出不出现明文或哈希。
- **登录**：`POST /auth/login` 对所有用户统一校验邮箱 + 密码；密码正确后直接创建一个服务端会话、设置 `pms_session`/`pms_csrf` 并返回 `AuthSession`（不含 `mfa_required`/`totp_enabled`）。不创建 MFA challenge、不设置 `pms_mfa` Cookie、不调用任何 TOTP 校验。登录失败限速：同 `(IP,email)` 15 分钟 5 次失败、同 IP 15 分钟 20 次失败；被限速直接 429，不进入密码校验。错误凭据统一 `401 INVALID_CREDENTIALS`，不区分邮箱是否存在。
- **会话与 Cookie**：会话 token/CSRF token 均为随机 256-bit；数据库仅存 `HMAC-SHA256(APP_SECRET_KEY, token)`；退出写 `sessions.revoked_at`，旧 Cookie 重放立即 401。`pms_session` HttpOnly/SameSite=Lax/Path=/；`pms_csrf` 非 HttpOnly/SameSite=Lax/Path=/；`Secure` 标志由 `PUBLIC_URL` 协议自动推导（仅 HTTPS 设置），HTTP 明文部署下不设置。不设置 Domain。会话空闲/绝对超时保持：加载会话时检查 `expires_at` 与 `last_seen_at + SESSION_IDLE_MINUTES`。
- **CSRF/来源**：除公开的登录/注册外，非安全方法强制有效会话、`X-CSRF-Token` 与会话内 HMAC 常量时间比较；若带 `Origin`/`Referer` 必须与 `PUBLIC_URL` 的 origin 一致；仅接受 JSON 请求体；未启用 CORS。`POST /api/v1/auth/totp/verify` 已不在 `PUBLIC_PATHS` 与路由表中：未登录返回 `401 UNAUTHENTICATED`，已登录且通过 CSRF 的请求返回 `404 NOT_FOUND`，不设置 `pms_mfa`。
- **修改密码**：需有效会话 + CSRF + 同源校验。先校验当前密码（错误返回 **400 `INVALID_CURRENT_PASSWORD`**，不使用 401 以免误触发前端登出；同用户 15 分钟 5 次失败限速，写 `change_password_failed` 审计），再校验新密码强度且不得与当前密码相同（`400 PASSWORD_UNCHANGED`）。成功后更新 `password_hash`/`updated_at`，撤销该用户除当前会话外全部未撤销会话，清空当前会话 `step_up_until`，并写 `password_changed` 审计（仅含撤销数量）。当前 Cookie/CSRF 不变，当前会话保持登录；旧密码立即无法登录，新密码可登录。**不需要、不读取、不校验动态码**。
- **步骤升级（step-up）**：`POST /auth/step-up` 请求体严格为 `{password}`；只校验当前已登录会话用户的当前密码，成功后仅更新当前会话 `step_up_until`（`STEP_UP_TTL_SECONDS`，默认 300 秒），不影响其他会话；密码错误返回 **`400 STEP_UP_FAILED`**（保留登录态，写失败审计并计入 5 分钟 5 次限速）；提交 `code` 或未知字段返回 `422`。前端仅 401 触发会话失效处理，`STEP_UP_FAILED` 只在弹窗内提示。
- **限速汇总**：登录/注册/改密/step-up/提醒测试/保险库 reveal/导出均有限速；超限返回 `429 RATE_LIMITED` + `Retry-After`（数据库持久化计数，单后端实例有效；多副本下共享 DB 计数仍需注意事务竞争）。
- **运维脚本**：`init_user` 幂等创建/定位管理员；`reset_password --email <邮箱>`（或默认 `ADMIN_EMAIL`）按 `ADMIN_PASSWORD` 重置目标用户密码、撤销目标用户全部会话、写 `reset_password` 审计，不打印密码/哈希；重置密码遵循 12–512 位与占位符规则。`--reset-totp` 已移除：传入时明确提示“TOTP 已移除”并以非零退出，不执行重置。轮换 `APP_SECRET_KEY` 会使全部会话自然失效。
- **审计**：登录成功/失败、注册/重复注册、修改密码成功/失败、步骤升级成功/失败、保险库创建/修改/删除/reveal、导出、提醒测试/重试、密码重置、主密钥轮换等事件写入 `audit_events`，带对应 `user_id`（未知邮箱登录失败等无用户事件为 `null`）；metadata 不含密码、保险库明文或完整凭据；历史 `totp_failed`/`reset_totp` 审计只读保留、不删除不改写。不提供审计查询 API，不进入导出；后续如新增查询必须按 `user_id` 过滤。

## 3. 多用户数据隔离

- **归属规则**：`brands`、`purchases`、`wishlist_items`、`subscriptions`、`assets`、`documents`、`insurance_policies`、`todos`、`tags`、`taggings`、`favorites` 均增加 `user_id NOT NULL`（FK `users.id ON DELETE CASCADE`）；`brand_stores`/`size_profiles` 继承品牌归属，`subscription_renewals` 继承订阅归属；`vault_items`、`notifications`、`reminder_jobs`、`user_settings`、`sessions`、`audit_events` 保持按用户。`mfa_challenges` 已随 `0003_remove_totp` 删除。
- **查询/写入**：所有列表、分页 `total`、计数、搜索、仪表盘、导出、标签/收藏/实体标题辅助函数以及请求体/查询中的外键引用（`brand_id`、`tag_ids`、`entity_id` 等）均按当前会话用户过滤或校验；跨用户访问他人资源、引用他人资源统一返回 `404 NOT_FOUND`（与真正不存在相同，避免资源枚举），且不产生部分写入。
- **同名唯一约束按用户**：`brands`/`tags` 的唯一约束为 `(user_id, lower(name))`；不同用户可同名，同一用户内重名仍 `409 CONFLICT`。`favorites` 主键为 `(user_id, entity_type, entity_id)`；`tagging` 强制标签、实体、关联同归属。
- **提醒调度器**：按 `UserSettings` 逐用户生成作业时只查询该用户自己的订阅/资产/证件/保险/待办；作业/通知写对应 `user_id`；幂等键作用域为 `(user_id, dedupe_key)`，不会为他人数据生成作业或重复生成。
- **导出**：`POST /api/v1/export` 只导出当前用户数据（含本人标签/收藏/通知/设置；`include_vault_metadata=true` 仅含本人保险库公开元数据），不含任何他人数据、密码哈希、TOTP/MFA 数据、会话、登录/注册尝试、审计或保险库密文；`schema_version` 保持 `1.0`。
- **管理员兼容**：迁移 `0002_multi_user` 把旧单用户库的业务数据归属现有管理员；`0003_remove_totp` 只删除 `mfa_challenges` 表与 `users` 的 5 个 TOTP 列，不改变管理员用户 ID、密码哈希、业务数据、提醒/通知/设置或保险库密文/DEK/nonce；保险库 AAD 仍绑定原 `user_id`，无需重加密。既有有效会话按原规则继续有效，旧 TOTP 种子不可恢复。

## 4. 保险库加密与主密钥

- `VAULT_MASTER_KEY` 接受 32 字节 Base64 或 64 位 hex；缺失/格式错误/占位符时后端拒绝启动（fail closed）。`VAULT_MASTER_KEY_VERSION` 正整数；可选 `VAULT_MASTER_KEY_PREVIOUS` 仅用于解密轮换窗口。
- 派生：`kek = HKDF-SHA256(master, info="pms-vault-kek-v1")`；仅用于保险库信封加密（TOTP KEK/AAD 已移除）。
- 信封加密：每条保险库记录随机 32 字节 DEK + 12 字节 nonce；载荷 JSON `{"secret","note"}` 用 AES-256-GCM(DEK) 加密，AAD 绑定 `item_id`/`payload_version`；DEK 用 KEK 做 AES-256-GCM 包装，AAD 绑定 `key_version`/`user_id`/`item_id`。算法固定 `AES-256-GCM`，拒绝未知算法/版本。
- 解密失败 fail closed：`VAULT_DECRYPT_FAILED(500)` 或 `VAULT_KEY_UNAVAILABLE(503)`；日志只记事件类型，不记录密文/密钥/明文。
- 列表/详情只返回公开元数据；不返回密文、DEK、nonce 或密钥本体。保险库条目按 `user_id` 查询，跨用户读写/reveal 统一 404；所有用户均通过**当前密码** step-up 操作敏感接口，不再要求 TOTP。
- reveal/写入密钥或加密备注/删除需要步骤升级；reveal 响应 `Cache-Control: no-store`；前端默认掩码、显示倒计时 30 秒自动隐藏，关闭弹窗/切换路由/页面隐藏立即清空；HTTP 非安全上下文下复制使用临时文本域回退，仍失败时展示可手动选择的明文视图；临时节点/选区/本地明文引用立即清理；明文不写入 URL/localStorage/sessionStorage/Pinia 持久化/console。
- 主密钥轮换：同时配置新当前密钥与旧上一把密钥 → 重启 → `rotate_master_key` 分批重包保险库 DEK 并验证 → 移除旧密钥。详见 `docs/OPERATIONS.md` 第 7 节。

## 5. 提醒与通知

- 站内通知、提醒作业与设置按用户隔离；导出仅含本人数据。
- 提醒内容只由非敏感业务字段生成；保险库条目永不作为提醒源；任何渠道载荷都不含保险库密钥、密码或主密钥；外部客户端错误摘要截断 ≤500 字符并清洗 URL/凭据。
- 渠道凭据（SMTP/飞书/webhook）来自部署环境变量，设置页只显示“已配置/未配置”，不返回主机/用户名/URL/secret；修改需重启后端生效。

## 6. 部署安全

- 容器非 root 运行；数据库与后端不发布宿主端口；Nginx 仅发布 `${PUBLIC_PORT:-18080}`。
- `deploy/.env`、`deploy/certs/`、`deploy/.secrets/`（历史遗留）、备份、`node_modules`、构建产物已加入 `.gitignore`；不提交真实凭据。
- 日志/响应头：`X-Request-ID`、`X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy: same-origin`；`/api/v1/auth`、`/api/v1/vault`、`/api/v1/export`、`/api/v1/settings` 带 `Cache-Control: no-store`。
- 旧 `deploy/.secrets/` 一次性文件清理只按文件名 `find ... -maxdepth 1 ... -print -delete`，不递归删除目录、不自动执行。

## 7. 已知风险与缓解

| 风险 | 缓解 |
|---|---|
| 单因子认证弱化（已接受） | 强密码策略、Argon2id、登录/注册/改密/step-up/reveal 限速、会话超时、HttpOnly/CSRF/同源校验；如未来恢复多因素需另立需求 |
| 无邮箱归属验证/无邮件找回 | 注册限速、强密码、审计；部署方知悉该边界 |
| 主密钥丢失/未备份 | 仅保险库密文永久不可恢复；必须离线备份并记录版本 |
| 保险库明文泄露 | reveal `no-store`、默认掩码、30 秒自动隐藏、关闭/切路由/页面隐藏清空、明文不入存储/日志/URL |
| 旧 TOTP 文件残留 | 部署文档提供按文件名一次性清理命令；新代码不再读取或生成 |
| 迁移 0003 删除种子不可恢复 | 升级前备份数据库与离线主密钥；回滚代码前恢复升级前备份；文档明确说明 |
