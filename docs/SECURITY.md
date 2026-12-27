# 安全说明（SECURITY）

## 1. 信任边界与假设

- 公网 → Nginx 之间由 TLS 终止（默认自签名或 `TLS_MODE=none` 明文 HTTP）；Nginx 与 FastAPI 在 Docker 内部网络通信；PostgreSQL 仅内部网络不发布宿主端口。
- 系统为**多用户**个人管理系统：每个注册账号只能访问自己的业务数据。归属用户只来自服务端会话（`pms_session`），不接受请求体/查询参数/路径中的任何 `user_id`。
- 主密钥存在于 `backend` 容器环境变量中。**服务器 root/容器控制权被攻破时，攻击者可读取主密钥并解密保险库**；当前无 HSM/KMS/外部密钥托管。
- 数据库备份仅含密文、哈希和业务数据，不含主密钥；主密钥必须单独离线备份。丢失主密钥将永久无法解密保险库与 TOTP 种子。
- 现有管理员账号（部署环境 `ADMIN_EMAIL`，线上为 `admin@pms.local`）保留其用户 ID、密码、TOTP 绑定、保险库密文与提醒数据，继续使用密码 + TOTP 登录；新注册用户 `totp_enabled=false`，使用密码单因子登录。
- 单机部署，无 HA；进程/容器异常由 Docker `restart: unless-stopped` 拉起。

## 2. 认证、会话与 CSRF

- **注册**：公开端点 `POST /api/v1/auth/register`，字段为邮箱 + 密码。邮箱 `trim + lower` 后复用 `EMAIL_RE` 且最长 320 字符；密码 12–512 个 Unicode 字符、非纯空白、不含 `change-me`（大小写不敏感）。注册成功返回 201，不创建会话、不设置 Cookie，写默认 `user_settings`。重复邮箱返回 `409 EMAIL_ALREADY_REGISTERED`（大小写/首尾空白变体视为同一邮箱），并发注册由 `lower(email)` 唯一索引兜底。
- **注册限速（数据库持久化）**：默认 15 分钟窗口，同 `(IP, 邮箱)` 最多 5 次、同 IP 最多 20 次进入注册处理逻辑的尝试（成功 201 与重复 409 均计入；Pydantic 422 与已限速 429 不计入）；超限 `429 RATE_LIMITED` + `Retry-After`。计数存于 `registration_attempts` 表，重启不失效，仅内部风控使用，不通过 API 返回、不进入导出。可选环境变量 `REGISTER_WINDOW_MINUTES` / `REGISTER_MAX_ATTEMPTS_PER_EMAIL` / `REGISTER_MAX_ATTEMPTS_PER_IP` 覆盖默认值，不新增必填配置。
- **无邮箱验证**：注册仅校验邮箱格式，不验证邮箱归属；可能被用于注册他人邮箱或滥用。当前通过注册限速、强密码、审计和后续可扩展邮件验证缓解；文档明确该安全边界。
- **密码存储**：所有密码（注册、改密、脚本重置）使用 Argon2id（memory 64 MiB、time 3、parallelism 4）哈希；邮箱不存在时执行虚拟 Argon2 校验降低时序差异；响应/日志/审计/导出不出现明文或哈希。
- **登录**：
  - 管理员（`totp_enabled=true`）：`POST /auth/login` 密码正确后仅创建一次性 `mfa_challenge`（5 分钟 TTL、最多 5 次尝试）并设置 `pms_mfa`（HttpOnly/SameSite=Strict，Path=/api/v1/auth），不创建会话；`POST /auth/totp/verify` 校验 6 位 TOTP（SHA1/30s/±1 步、要求时间步大于 `totp_last_used_step` 防重放）后才创建服务端会话。
  - 新用户（`totp_enabled=false`）：密码正确后直接创建服务端会话、设置 `pms_session`/`pms_csrf` 并返回 `mfa_required:false` 与会话载荷。
  - 登录失败限速保持不变：同 `(IP,email)` 15 分钟 5 次失败、同 IP 15 分钟 20 次失败；被限速直接 429，不进入密码校验。
- **会话与 Cookie**：会话 token/CSRF token 均为随机 256-bit；数据库仅存 `HMAC-SHA256(APP_SECRET_KEY, token)`；退出写 `sessions.revoked_at`，旧 Cookie 重放立即 401。`pms_session` HttpOnly/SameSite=Lax/Path=/；`pms_csrf` 非 HttpOnly/SameSite=Lax/Path=/；`Secure` 标志由 `PUBLIC_URL` 协议自动推导（仅 HTTPS 设置），HTTP 明文部署下不设置。不设置 Domain。
- **CSRF/来源**：非安全方法（除公开的登录/注册/TOTP 验证）强制 `X-CSRF-Token` 与会话内 HMAC 常量时间比较；若带 `Origin`/`Referer` 必须与 `PUBLIC_URL` 的 origin 一致；仅接受 JSON 请求体；未启用 CORS。
- **修改密码**：需有效会话 + CSRF + 同源校验。先校验当前密码（错误返回 **400 `INVALID_CURRENT_PASSWORD`**，不使用 401 以免误触发前端登出；同用户 15 分钟 5 次失败限速，写 `change_password_failed` 审计），再校验新密码强度且不得与当前密码相同（`400 PASSWORD_UNCHANGED`）。成功后更新 `password_hash`/`updated_at`，撤销该用户除当前会话外全部未撤销会话，清空当前会话 `step_up_until`，将该用户所有未消费 `mfa_challenges` 标记作废，并写 `password_changed` 审计（仅含撤销数量）。当前 Cookie/CSRF 不变，当前会话保持登录；旧密码立即无法登录，新密码可登录，管理员 TOTP 绑定不受影响。
- **步骤升级（step-up）**：`POST /auth/step-up` 对无 TOTP 用户只校验当前密码（`code` 可省略）；对 TOTP 管理员必须校验当前密码 + 6 位 TOTP。成功后给当前会话 5 分钟敏感操作授权；失败 5 分钟 5 次限速；不影响其他会话。
- **限速汇总**：登录/注册/改密/step-up/提醒测试/保险库 reveal/导出均有限速；超限返回 `429 RATE_LIMITED` + `Retry-After`（数据库持久化计数，单后端实例有效；多副本下共享 DB 计数仍需注意事务竞争）。
- **运维脚本**：`reset_totp` / `init_user --reset-password --reset-totp` 可按目标邮箱/管理员重置，撤销目标用户全部会话并作废其未消费 MFA challenge；重置密码同样遵循 12–512 位与占位符规则。轮换 `APP_SECRET_KEY` 会使全部会话与 challenge 自然失效。
- **审计**：登录成功/失败、注册/重复注册、修改密码成功/失败、步骤升级成功/失败、保险库创建/修改/删除/reveal、导出、提醒测试/重试、TOTP/密码重置、主密钥轮换等事件写入 `audit_events`，带对应 `user_id`（未知邮箱登录失败等无用户事件为 `null`）；metadata 不含密码、TOTP、保险库明文或完整凭据。不提供审计查询 API，不进入导出；后续如新增查询必须按 `user_id` 过滤。

## 3. 多用户数据隔离

- **归属规则**：`brands`、`purchases`、`wishlist_items`、`subscriptions`、`assets`、`documents`、`insurance_policies`、`todos`、`tags`、`taggings`、`favorites` 均增加 `user_id NOT NULL`（FK `users.id ON DELETE CASCADE`）；`brand_stores`/`size_profiles` 继承品牌归属，`subscription_renewals` 继承订阅归属；`vault_items`、`notifications`、`reminder_jobs`、`user_settings`、`sessions`、`mfa_challenges`、`audit_events` 保持按用户。
- **查询/写入**：所有列表、分页 `total`、计数、搜索、仪表盘、导出、标签/收藏/实体标题辅助函数以及请求体/查询中的外键引用（`brand_id`、`tag_ids`、`entity_id` 等）均按当前会话用户过滤或校验；跨用户访问他人资源、引用他人资源统一返回 `404 NOT_FOUND`（与真正不存在相同，避免资源枚举），且不产生部分写入。
- **同名唯一约束按用户**：`brands`/`tags` 的唯一约束为 `(user_id, lower(name))`；不同用户可同名，同一用户内重名仍 `409 CONFLICT`。`favorites` 主键为 `(user_id, entity_type, entity_id)`；`tagging` 强制标签、实体、关联同归属。
- **提醒调度器**：按 `UserSettings` 逐用户生成作业时只查询该用户自己的订阅/资产/证件/保险/待办；作业/通知写对应 `user_id`；幂等键作用域为 `(user_id, dedupe_key)`，不会为他人数据生成作业或重复生成。
- **导出**：`POST /api/v1/export` 只导出当前用户数据（含本人标签/收藏/通知/设置；`include_vault_metadata=true` 仅含本人保险库公开元数据），不含任何他人数据、密码哈希、TOTP、会话、MFA challenge、登录/注册尝试、审计或保险库密文。
- **管理员兼容**：迁移 `0002_multi_user` 把旧单用户库的业务数据归属现有管理员，不改变管理员用户 ID、密码哈希、TOTP 密文/nonce/key_version、保险库密文/DEK/nonce；保险库 AAD 仍绑定原 `user_id`，无需重加密。

## 4. 保险库加密与主密钥

- `VAULT_MASTER_KEY` 接受 32 字节 Base64 或 64 位 hex；缺失/格式错误/占位符时后端拒绝启动（fail closed）。`VAULT_MASTER_KEY_VERSION` 正整数；可选 `VAULT_MASTER_KEY_PREVIOUS` 仅用于解密轮换窗口。
- 派生：`kek = HKDF-SHA256(master, info="pms-vault-kek-v1")`；`totp_kek = HKDF-SHA256(master, info="pms-totp-kek-v1")`，域分离。
- 信封加密：每条保险库记录随机 32 字节 DEK + 12 字节 nonce；载荷 JSON `{"secret","note"}` 用 AES-256-GCM(DEK) 加密，AAD 绑定 `item_id`/`payload_version`；DEK 用 KEK 做 AES-256-GCM 包装，AAD 绑定 `key_version`/`user_id`/`item_id`。算法固定 `AES-256-GCM`，拒绝未知算法/版本。
- TOTP 种子用 `totp_kek` AES-256-GCM 加密，AAD 绑定用户 ID 与密钥版本；不存明文、不通过 API 返回。
- 解密失败 fail closed：`VAULT_DECRYPT_FAILED(500)` 或 `VAULT_KEY_UNAVAILABLE(503)`；日志只记事件类型，不记录密文/密钥/明文。
- 列表/详情只返回公开元数据；不返回密文、DEK、nonce 或密钥本体。保险库条目按 `user_id` 查询，跨用户读写/reveal 统一 404；无 TOTP 用户通过仅密码 step-up 操作，TOTP 管理员仍要求密码 + TOTP。
- reveal/写入密钥或加密备注/删除需要步骤升级；reveal 响应 `Cache-Control: no-store`；前端默认掩码、显示倒计时 30 秒自动隐藏，关闭弹窗/切换路由/页面隐藏立即清空；明文不写入 URL/localStorage/sessionStorage/Pinia 持久化/console。
- 主密钥轮换：同时配置新当前密钥与旧上一把密钥 → 重启 → `rotate_master_key` 分批重包 DEK 并重加密所有用户 TOTP 种子 → 验证 → 移除旧密钥。详见 `docs/OPERATIONS.md` 第 7 节。

## 5. 日志、通知、导出与错误处理

- 后端结构化 JSON 日志只记录时间/级别/请求 ID/方法/路径（不含查询串）/状态/耗时/user_id/error_code；不记录请求体、响应体、Cookie、Authorization、查询参数、密钥或外部凭据；关闭 Uvicorn 默认访问日志。
- Nginx 访问日志不含 `$args`、Referer、Cookie；错误日志不打印请求体。
- 全局异常与 422 校验错误只返回字段路径与通用消息，**不回显输入值**（尤其 `secret`/`password`/`code`/`note`）；不返回堆栈/SQL/连接串。`Cache-Control: no-store` 覆盖 `/api/v1/auth/*`、`/api/v1/vault/*`、`/api/v1/export`、`/api/v1/settings`。
- 提醒内容只由非敏感业务字段生成；保险库条目永不作为提醒源；任何渠道载荷都不含保险库密钥、TOTP 种子或主密钥；外部客户端错误摘要截断 ≤500 字符并清洗 URL/凭据。
- JSON 导出为白名单（见第 3 节）；`schema_version` 保持 `1.0`。

## 6. 外部提醒渠道与共享出口

- SMTP / 飞书 / webhook 凭据仍是部署级全局配置；各用户的渠道开关、通知邮箱、提醒内容与作业归属按用户隔离。
- 若多个用户都启用了同一全局外部渠道，消息会发送到该部署配置的目标地址（例如同一 SMTP 收件人或同一飞书机器人目标）；这是部署级共享出口，不属于 API 越权，但部署方需知晓。站内通知、提醒作业列表与 API 数据仍严格按用户隔离。

## 7. 输入校验与攻击面

- Pydantic v2 严格模型（`extra="forbid"`）校验长度/枚举/数值/日期/URL（仅 http/https、≤2048）；`remind_days` 0–365、去重、最多 5 个；`tag_ids` 最多 50；保险库 `secret` 1–32768 字节 UTF-8；金额 0–9999999999.99 且最多两位小数；未知字段返回 422。
- 搜索对 `%`、`_`、`\` 转义；排序字段白名单；全部使用 ORM/参数化 SQL；分页 ≤100；跨用户 `tag_id`/`favorite` 过滤不得探测他人数据。
- 服务端只请求环境变量配置的 SMTP/飞书/webhook 地址，不接受 API 传入 URL；HTTP 调用禁止重定向、设置超时；SMTP 默认校验证书（生产不应关闭）。
- 证书/私钥与会话 Cookie：HTTPS 下 `Secure`；`TLS_MODE=none` 明文 HTTP 下 Cookie 自动去掉 `Secure`（部署方需自行评估明文链路风险并限制网络暴露）。CSP `default-src 'self'`、禁止 `unsafe-eval` 与第三方脚本；`style-src 'unsafe-inline'` 用于 Element Plus 样式。
- 不提供文件上传/附件存储；证件号码、保单号等敏感标识引导到保险库。
- `.env`、`deploy/certs/`、`deploy/.secrets/`、备份、`node_modules`、构建产物已加入 `.gitignore`。

## 8. 已知限制与残余风险

| 风险 | 说明 |
|---|---|
| 无邮箱验证 | 注册只校验邮箱格式，不验证邮箱归属；可能被用于注册他人邮箱。通过限速、强密码、审计与后续邮件验证扩展缓解 |
| 新用户无 TOTP | 新账号为密码单因子登录；保险库等敏感操作仅密码 step-up。管理员继续使用密码 + TOTP；后续如需全员 TOTP 需另立需求 |
| 共享外部提醒渠道 | SMTP/飞书/webhook 为部署级全局配置，多用户启用时可能发往同一目标地址；API/站内通知/作业仍按用户隔离 |
| 注册限速单实例假设 | 数据库计数在单后端实例下有效；多副本时可共享 DB 计数但需注意事务竞争，本期不引入 Redis |
| 服务器 root 被攻破 | 可读取环境变量主密钥并解密保险库；无 HSM/KMS，需依赖主机安全与最小暴露 |
| 主密钥丢失/未备份 | 保险库与 TOTP 种子永久不可恢复；必须离线备份并记录版本 |
| TOTP 设备丢失 | 管理员 TOTP 仅能由运维执行 `reset_totp` 重置并撤销目标用户会话 |
| 迁移回滚 | `deploy/rollback.sh` 不回滚数据库；升级到多用户 schema 后回退代码可能不兼容，必须先用备份恢复匹配数据库；迁移降级仅用于开发/测试且多用户数据降级会丢失归属 |
| 自签名证书/HTTP | 首次访问需手动确认；HSTS 默认关闭；`TLS_MODE=none` 为明文 HTTP，存在链路窃听风险 |
| 至少一次投递 | 外部超时/重试可能重复发送；幂等键防重复入队，不承诺 Exactly-Once |
| 浏览器密码管理器 | 可能记录保险库/登录密码输入；输入已禁用自动完成/拼写检查，但无法完全阻止，请勿在公用设备使用 |
| 单机可用性 | 服务器故障期间不可用；依赖备份恢复，不承诺 HA |
| 真实外部渠道 | 凭据由用户部署时注入，不写入仓库；真实发送验收需用户提供凭据 |
| 审计查询页 | 本期不提供网页查询界面/API，审计事件入库并随备份保存；导出不包含审计 |
