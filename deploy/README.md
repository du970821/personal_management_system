# 发布说明（deploy/）

本目录是「需求交付全流程」LOOP 的**发布契约**：运维部署节点在目标机上只执行这里的脚本，
不会临时拼命令。脚本必须随代码一起评审。

## 目录

| 文件 | 作用 |
|---|---|
| `deploy.sh` | 唯一发布入口，幂等。`bash deploy/deploy.sh`（可加 `--dry-run` 只打印不执行） |
| `smoke.sh` | 发布后冒烟：`curl` 关键端点，任一非 200 即 exit 1 |
| `rollback.sh` | 回滚到上一提交，静态文件退回 `web.prev` |

## 目标机目录布局（/opt/personal_management_system）

```
/opt/personal_management_system/
├─ repo/     # 本仓库的 git 检出（deploy.sh 自动 clone / fetch）
├─ venv/     # 后端 Python 虚拟环境
├─ web/      # 前端构建产物（nginx 静态根），上一版在 web.prev
└─ .current_commit
```

## 环境变量（可覆盖默认值）

| 变量 | 默认 | 说明 |
|---|---|---|
| `APP_DIR` | `/opt/personal_management_system` | 部署根目录 |
| `REPO_URL` | `https://github.com/du970821/personal_management_system.git` | 仓库地址 |
| `BRANCH` | `main` | 发布分支 |
| `SERVICE` | `pms-backend` | systemd 单元名 |
| `SMOKE_BASE` | `http://127.0.0.1:8000` | 冒烟地址 |
| `SMOKE_PATHS` | `/ /api/health` | 冒烟路径（空格分隔） |

## 前置组件（一次性，见 `examples/`）

1. `examples/pms-backend.service` → `/etc/systemd/system/pms-backend.service`，`systemctl daemon-reload && systemctl enable --now pms-backend`
2. `examples/nginx-pms.conf` → `/etc/nginx/sites-enabled/pms.conf`，`nginx -t && nginx -s reload`
3. 后端监听 `127.0.0.1:8000`，提供 `GET /api/health`（供冒烟）。

## 约定

- 不在此目录写任何密码、令牌、私钥。
- `deploy.sh` 失败即非零退出；失败不回滚，由人工执行 `bash deploy/rollback.sh`。
- 修改部署方式（端口、目录、服务名）时，同步改本文件与 `deploy.sh` 默认值。
