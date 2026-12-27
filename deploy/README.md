# 发布说明（deploy/）

本目录是「需求交付全流程」LOOP 的**发布契约**：运维部署节点在目标机上只执行这里的脚本，
不会临时拼命令。脚本必须随代码一起评审。

## 目录

| 文件 | 作用 |
|---|---|
| `deploy.sh` | 唯一发布入口，幂等。`bash deploy/deploy.sh`（`--dry-run` 只打印不执行） |
| `smoke.sh` | 发布后冒烟：`curl` 首页与 `/api/v1/health`，任一非 200 即 exit 1 |
| `rollback.sh` | 回滚到上一提交并重建容器 |
| `docker-compose.yml` | **应用方提供**：postgres + fastapi + nginx（同域前端，端口自选，默认 18080） |
| `.env.example` | **应用方提供**：环境变量模板（数据库、SECRET、主密钥、SMTP、飞书 webhook…） |

## 目标机目录布局（/opt/personal_management_system）

```
/opt/personal_management_system/
├─ repo/     # 本仓库的 git 检出（deploy.sh 自动 clone / fetch）
└─ .current_commit
```

## 环境变量（可覆盖默认值）

| 变量 | 默认 | 说明 |
|---|---|---|
| `APP_DIR` | `/opt/personal_management_system` | 部署根目录 |
| `REPO_URL` | `https://github.com/du970821/personal_management_system.git` | 仓库地址 |
| `BRANCH` | `main` | 发布分支 |
| `PUBLIC_PORT` | `18080` | 对外端口（80/8080 已被宿主占用，勿用） |
| `SMOKE_URLS` | `http://127.0.0.1:18080/ http://127.0.0.1:18080/api/v1/health` | 冒烟 URL 列表 |

## 前置要求

- 目标机已装 Docker 与 `docker compose`（v2 插件）；`docker ps` 可用。
- 云服务器安全组 / 防火墙放行 `PUBLIC_PORT`（默认 18080）。
- 首次发布若没有 `deploy/.env`，`deploy.sh` 会由 `.env.example` 复制一份；真实密钥（DB 密码、主密钥、SMTP、飞书 webhook）由部署时注入，不写进仓库。

## 约定

- 不在此目录写任何密码、令牌、私钥。
- `deploy.sh` 失败即非零退出；失败不自动回滚，由人工执行 `bash deploy/rollback.sh`。
- 修改端口、目录、服务名时同步改本文件与脚本默认值。
