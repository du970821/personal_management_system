# 发布说明（deploy/）

本目录是「个人管理系统」的发布契约与运维脚本集合。运维部署节点在目标机上只执行这里的脚本，不临时拼命令。脚本随代码一起评审，不包含任何密码/令牌。

## 目录

| 文件 | 作用 |
|---|---|
| `docker-compose.yml` | 三服务：`db`（PostgreSQL 16，仅内部网络）+ `backend`（FastAPI，内部 8000）+ `nginx`（Vue SPA 静态 + `/api/v1` 反代，HTTPS 8443 → 宿主 `${PUBLIC_PORT:-18080}`） |
| `.env.example` | 环境变量模板（全部为占位符，无真实凭据） |
| `gen_secrets.sh` | 生成 `POSTGRES_PASSWORD`、`APP_SECRET_KEY`、`VAULT_MASTER_KEY` 并写入 `deploy/.env`（默认仅替换空/占位值；`--force` 需显式确认并安全轮换，不打印密钥） |
| `deploy.sh` | 唯一发布入口，幂等，支持 `--dry-run`；校验 Docker/Compose、`.env` 必填项与占位符；同步代码、构建启动、等待健康、输出访问地址 |
| `smoke.sh` | 发布后冒烟：默认检查 `https://127.0.0.1:${PUBLIC_PORT}/` 与 `/api/v1/health`，任一非 200 或 `db != ok` 即 exit 1；自签名默认 `-k`，`SMOKE_INSECURE=0` 可校验证书 |
| `init.sh` | 首次初始化：迁移、创建单用户与 TOTP QR（写入 `deploy/.secrets/`）、可选 `--demo` 示例数据；`--reset-totp` / `--reset-password` 转发运维脚本 |
| `backup.sh` | `pg_dump -Fc` 备份到 `BACKUP_DIR`（默认 `/opt/personal_management_system/backups`），文件 600、目录 700，按保留天数清理 |
| `restore.sh` | 从备份恢复（必须 `--yes`）：停止 backend/nginx、重建数据库、`pg_restore`、启动并检查迁移；需匹配主密钥版本 |
| `rollback.sh` | 回退上一提交并重建容器；**不回滚数据库迁移/数据**，涉及不兼容迁移时需先备份并恢复匹配数据库备份 |

## 目标机目录布局（/opt/personal_management_system）

```
/opt/personal_management_system/
├─ repo/                 # 本仓库的 git 检出（deploy.sh 自动 clone / fetch）
├─ backups/              # backup.sh 默认输出目录（700，备份 600）
└─ .current_commit       # 最近一次 deploy.sh 部署的提交
```

## 环境变量（可覆盖脚本默认值）

| 变量 | 默认 | 说明 |
|---|---|---|
| `APP_DIR` | `/opt/personal_management_system` | 部署根目录 |
| `REPO_URL` | `https://github.com/du970821/personal_management_system.git` | 仓库地址 |
| `BRANCH` | `main` | 发布分支 |
| `SMOKE_URLS` | `https://127.0.0.1:18080/ https://127.0.0.1:18080/api/v1/health` | 冒烟 URL 列表 |
| `SMOKE_INSECURE` | `1` | 自签名证书模式默认跳过校验；`0` 时校验证书 |

`PUBLIC_HOST`、`PUBLIC_PORT`、`PUBLIC_URL` 等以 `deploy/.env` 为准（`deploy.sh`/`smoke.sh` 从 `.env` 读取，不再写死 18080 之外的值）。

## 标准发布顺序

1. 准备 `deploy/.env`：`cp deploy/.env.example deploy/.env && bash deploy/gen_secrets.sh`，填写 `PUBLIC_HOST`（公网 IP 或域名）和 `ADMIN_EMAIL`，`chmod 600 deploy/.env`。
2. `bash deploy/deploy.sh --dry-run` 检查（无副作用），再执行 `bash deploy/deploy.sh`。
3. 首次：`bash deploy/init.sh`（可选 `--demo`）→ 扫码绑定 TOTP → 删除 `deploy/.secrets/` 一次性文件并清空 `.env` 中的 `ADMIN_PASSWORD`。
4. `bash deploy/smoke.sh`。
5. 公网访问：`https://<PUBLIC_HOST>:<PUBLIC_PORT>`（默认 18080），首次需在浏览器确认自签名证书告警；仅开放该端口到公网。

## 密钥生成与 `--force` 安全约束

- 首次执行 `bash deploy/gen_secrets.sh` 只填充空值/占位符；重复执行不会改变已有真实值（幂等）。
- `--force` 不会在已有真实密钥时直接覆盖：必须额外设置 `GEN_SECRETS_FORCE_CONFIRM=yes` 才会执行，否则脚本非零退出且 `.env` 保持不变。
- 确认后的 `--force` 行为：
  - `APP_SECRET_KEY` 轮换（全部登录会话失效）；
  - `VAULT_MASTER_KEY` 轮换并**自动保留旧密钥**到 `VAULT_MASTER_KEY_PREVIOUS`、旧版本到 `VAULT_MASTER_KEY_PREVIOUS_VERSION`，同时把 `VAULT_MASTER_KEY_VERSION` 加 1；之后按 `docs/OPERATIONS.md` 第 7 节重启并运行 `rotate_master_key`，验证成功后再移除旧密钥；`VAULT_MASTER_KEY_PREVIOUS` 非空时再次 `--force` 会被拒绝，避免覆盖尚未迁移完成的旧主密钥；
  - `POSTGRES_PASSWORD` **默认保留**：PostgreSQL 数据卷首次初始化后不会因 `.env` 变化而更新角色密码，直接覆盖会导致后端无法连接数据库。确需同时改密时，先在数据库内 `ALTER USER`（或计划重建数据卷），再设置 `GEN_SECRETS_CHANGE_POSTGRES_PASSWORD=yes` 执行 `--force`。
- 执行前务必离线备份 `.env` 中的 `VAULT_MASTER_KEY` / 版本号与数据库备份；误操作可能导致保险库/TOTP 密文不可解密。

## 约定与限制

- 不在本目录写任何密码、令牌、私钥；`.env`、`certs/`、`.secrets/`、备份目录已加入 `.gitignore`。
- `deploy.sh` 失败即非零退出；失败不自动回滚，由人工执行 `bash deploy/rollback.sh`（并视需要恢复数据库备份）。
- 修改端口需同步 `.env` 的 `PUBLIC_PORT`/`PUBLIC_URL`、安全组/防火墙、证书 SAN（删除旧 `deploy/certs/` 让 nginx 重新生成或重新申请）并重新部署。
- SMTP / 飞书 / webhook 真实凭据仅由用户在部署时写入 `.env`，不提交仓库、不打印到日志。
- 真实外网验收、真实渠道发送与备份恢复演练证据记录在部署报告与 `docs/OPERATIONS.md` 对应流程中；本目录脚本不伪造结果。
