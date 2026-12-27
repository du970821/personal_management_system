# 安全说明（SECURITY）

## 1. 信任边界与假设

- 公网 → Nginx 之间由 TLS 终止；Nginx 与 FastAPI 在 Docker 内部网络通信；PostgreSQL 仅内部网络不发布宿主端口。
- 主密钥存在于 `backend` 容器环境变量中。**服务器 root/容器控制权被攻破时，攻击者可读取主密钥并解密保险库**；首版无 HSM/KMS/外部密钥托管。
- 数据库备份仅含密文、哈希和业务数据，不含主密钥；主密钥必须单独离线备份。丢失主密钥将永久无法解密保险库与 TOTP 种子。
- 单用户系统，无注册、无多用户、无共享、无角色分级。
- 单机部署，无 HA；进程/容器异常由 Docker `restart: unless-stopped` 拉起。

## 2. 认证、会话与 CSRF

- 单用户不开放注册；`/auth/register` 等未实现路径返回 404/405，前端无注册入口。
- 密码使用 Argon2id（memory 64 MiB、time 3、parallelism 4）；邮箱不存在时执行虚拟 Argon2 校验降低时序差异。
- 登录分两步：`POST /auth/login` 成功后仅创建一次性 `mfa_challenge`（5 分钟 TTL、最多 5 次尝试）并设置 `pms_mfa`（Secure/HttpOnly/SameSite=Strict，Path=/api/v1/auth）；`POST /auth/totp/verify` 校验 6 位 TOTP（SHA1/30s/±1 步、要求时间步大于 `totp_last_used_step` 防重放）后才创建服务端会话。
- 会话 token/CSRF token 均为随机 256-bit；数据库仅存 `HMAC-SHA256(APP_SECRET_KEY, token)`；退出写 `sessions.revoked_at`，旧 Cookie 重放立即 401。
- Cookie：`pms_session` Secure/HttpOnly/SameSite=Lax/Path=/（host-only）；`pms_csrf` Secure/SameSite=Lax/Path=/（非 HttpOnly，供前端读取）；不设置 Domain。必须使用 HTTPS。
- 非安全方法（除登录/TOTP 验证）强制 `X-CSRF-Token` 与会话内 HMAC 常量时间比较；若带 `Origin`/`Referer` 必须与 `PUBLIC_URL` 的 origin 一致；仅接受 JSON 请求体；未启用 CORS。
- 限速（数据库持久化）：密码登录同 `(IP,email)` 15 分钟 5 次失败、同 IP 15 分钟 20 次失败；TOTP challenge 最多 5 次且同用户 5 分钟 10 次失败；步骤升级 5 分钟 5 次失败；测试提醒 5 次/分钟；保险库 reveal 30 次/分钟；导出 10 次/小时；超限返回 `429 RATE_LIMITED` + `Retry-After`。
- 步骤升级：`POST /auth/step-up` 校验当前密码 + TOTP，给当前会话 5 分钟敏感操作授权；不影响其他会话。
- 重置 TOTP/密码撤销该用户全部会话；轮换 `APP_SECRET_KEY` 会使全部会话与 challenge 自然失效。

## 3. 保险库加密与主密钥

- `VAULT_MASTER_KEY` 接受 32 字节 Base64 或 64 位 hex；缺失/格式错误/占位符时后端拒绝启动（fail closed）。`VAULT_MASTER_KEY_VERSION` 正整数；可选 `VAULT_MASTER_KEY_PREVIOUS` 仅用于解密轮换窗口。
- 派生：`kek = HKDF-SHA256(master, info="pms-vault-kek-v1")`；`totp_kek = HKDF-SHA256(master, info="pms-totp-kek-v1")`，域分离。
- 信封加密：每条保险库记录随机 32 字节 DEK + 12 字节 nonce；载荷 JSON `{"secret","note"}` 用 AES-256-GCM(DEK) 加密，AAD 绑定 `item_id`/`payload_version`；DEK 用 KEK 做 AES-256-GCM 包装，AAD 绑定 `key_version`/`user_id`/`item_id`。算法固定 `AES-256-GCM`，拒绝未知算法/版本。
- TOTP 种子用 `totp_kek` AES-256-GCM 加密，AAD 绑定用户 ID 与密钥版本；不存明文、不通过 API 返回。
- 解密失败 fail closed：`VAULT_DECRYPT_FAILED(500)` 或 `VAULT_KEY_UNAVAILABLE(503)`；日志只记事件类型，不记录密文/密钥/明文。
- 列表/详情只返回公开元数据（名称、类型、账号标签、URL、标签、收藏、`has_note`、密钥版本、时间戳）；不返回密文、DEK、nonce 或密钥本体。
- reveal/写入密钥或加密备注/删除需要步骤升级；reveal 响应 `Cache-Control: no-store`；前端默认掩码、显示倒计时 30 秒自动隐藏，关闭弹窗/切换路由/页面隐藏立即清空；明文不写入 URL/localStorage/sessionStorage/Pinia 持久化/console。
- 主密钥轮换：同时配置新当前密钥与旧上一把密钥 → 重启 → `rotate_master_key` 分批重包 DEK 并重加密 TOTP 种子 → 验证 → 移除旧密钥。详见 `docs/OPERATIONS.md` 第 7 节。

## 4. 日志、通知、导出与错误处理

- 后端结构化 JSON 日志只记录时间/级别/请求 ID/方法/路径（不含查询串）/状态/耗时/user_id/error_code；不记录请求体、响应体、Cookie、Authorization、查询参数、密钥或外部凭据；关闭 Uvicorn 默认访问日志。
- Nginx 访问日志不含 `$args`、Referer、Cookie；错误日志不打印请求体。
- 全局异常与 422 校验错误只返回字段路径与通用消息，**不回显输入值**（尤其 `secret`/`password`/`code`/`note`）；不返回堆栈/SQL/连接串。
- 提醒内容只由非敏感业务字段生成；保险库条目永不作为提醒源；任何渠道载荷都不含保险库密钥、TOTP 种子或主密钥；外部客户端错误摘要截断 ≤500 字符并清洗 URL/凭据。
- JSON 导出为白名单：不含 `password_hash`、TOTP 密文/nonce、会话、MFA challenge、登录尝试、审计详情、保险库密文/密钥/加密备注；保险库公开元数据仅在请求显式 `include_vault_metadata=true` 时输出（默认省略 `vault`）。
- 审计事件覆盖登录成功/失败、步骤升级成功/失败、保险库创建/修改/删除/reveal、导出、提醒测试/重试、TOTP/密码重置、主密钥轮换；metadata 不含密钥/明文/完整凭据。

## 5. 输入校验与攻击面

- Pydantic v2 校验长度/枚举/数值/日期/URL（仅 http/https、≤2048）；`remind_days` 0–365、去重、最多 5 个；`tag_ids` 最多 50；保险库 `secret` 1–32768 字节 UTF-8；金额 0–9999999999.99 且最多两位小数。
- 搜索对 `%`、`_`、`\` 转义；排序字段白名单；全部使用 ORM/参数化 SQL；分页 ≤100。
- 服务端只请求环境变量配置的 SMTP/飞书/webhook 地址，不接受 API 传入 URL；HTTP 调用禁止重定向、设置超时；SMTP 默认校验证书（生产不应关闭）。
- 证书/私钥与会话 Cookie 均要求 HTTPS；CSP `default-src 'self'`、禁止 `unsafe-eval` 与第三方脚本；`style-src 'unsafe-inline'` 用于 Element Plus 样式。
- 不提供文件上传/附件存储；证件号码、保单号等敏感标识引导到保险库。
- `.env`、`deploy/certs/`、`deploy/.secrets/`、备份、`node_modules`、构建产物已加入 `.gitignore`。

## 6. 已知限制与残余风险

| 风险 | 说明 |
|---|---|
| 服务器 root 被攻破 | 可读取环境变量主密钥并解密保险库；无 HSM/KMS，需依赖主机安全与最小暴露 |
| 主密钥丢失/未备份 | 保险库与 TOTP 种子永久不可恢复；必须离线备份并记录版本 |
| TOTP 设备丢失 | 仅能由运维执行 `reset_totp` 重置并撤销全部会话 |
| 自签名证书 | 首次访问需手动确认；HSTS 默认关闭；后续可替换可信证书 |
| 至少一次投递 | 外部超时/重试可能重复发送；幂等键防重复入队，不承诺 Exactly-Once |
| 浏览器密码管理器 | 可能记录保险库输入；输入已禁用自动完成/拼写检查，但无法完全阻止，请勿在公用设备使用 |
| 单机可用性 | 服务器故障期间不可用；依赖备份恢复，不承诺 HA |
| 真实外部渠道 | 凭据由用户部署时注入，不写入仓库；真实发送验收需用户提供凭据 |
| IP 直连 Secure Cookie | 必须使用 HTTPS；明文 HTTP 无法登录 |
| 审计查询页 | 首版不提供网页查询界面，审计事件入库并随备份保存 |
