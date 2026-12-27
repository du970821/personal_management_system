#!/usr/bin/env bash
# 生成运行时密钥并写入 deploy/.env（默认仅替换空值/占位值；--force 需显式确认且安全轮换）
# 不打印任何密钥；不生成/打印 ADMIN_PASSWORD
#
# --force 保护：
#   - 已有真实密钥时必须设置 GEN_SECRETS_FORCE_CONFIRM=yes，否则拒绝并保持 .env 不变；
#   - VAULT_MASTER_KEY 轮换时自动把旧主密钥保留到 VAULT_MASTER_KEY_PREVIOUS 并递增版本，
#     之后必须运行 rotate_master_key 并验证成功后才能清理旧密钥；
#   - VAULT_MASTER_KEY_PREVIOUS 仍存在时拒绝再次 --force，避免覆盖尚未迁移完成的旧主密钥；
#   - POSTGRES_PASSWORD 默认保留（数据库角色密码不会因 .env 变化而更新）；
#     如确需同时改密，额外设置 GEN_SECRETS_CHANGE_POSTGRES_PASSWORD=yes，并按文档先改库内密码。
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${ENV_FILE:-$SCRIPT_DIR/.env}"
EXAMPLE_FILE="$SCRIPT_DIR/.env.example"
FORCE=0
[ "${1:-}" = "--force" ] && FORCE=1

umask 077
if [ ! -f "$ENV_FILE" ]; then
  cp "$EXAMPLE_FILE" "$ENV_FILE"
fi
chmod 600 "$ENV_FILE"

python3 - "$ENV_FILE" "$FORCE" <<'PY'
import base64
import os
import re
import secrets
import sys
from pathlib import Path

env_path = Path(sys.argv[1])
force = sys.argv[2] == "1"
confirm = os.environ.get("GEN_SECRETS_FORCE_CONFIRM", "").strip().lower() == "yes"
allow_db_change = os.environ.get("GEN_SECRETS_CHANGE_POSTGRES_PASSWORD", "").strip().lower() == "yes"
text = env_path.read_text(encoding="utf-8")
lines = text.splitlines()


def is_unset(value: str | None) -> bool:
    if value is None:
        return True
    value = value.strip().strip('"').strip("'")
    return value == "" or bool(re.search(r"(change-me|changeme|replace-me|placeholder)", value, re.I))


def read_value(key: str) -> str | None:
    for line in lines:
        if line.startswith(f"{key}="):
            return line.split("=", 1)[1]
    return None


def write_value(key: str, value: str) -> None:
    global lines
    found = False
    new_lines = []
    for line in lines:
        if line.startswith(f"{key}="):
            new_lines.append(f"{key}={value}")
            found = True
        else:
            new_lines.append(line)
    if not found:
        new_lines.append(f"{key}={value}")
    lines = new_lines


def clean_value(key: str) -> str:
    value = (read_value(key) or "").strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1]
    return value


def is_real(key: str) -> bool:
    return not is_unset(read_value(key))


existing_real = [k for k in ("POSTGRES_PASSWORD", "APP_SECRET_KEY", "VAULT_MASTER_KEY") if is_real(k)]

if force and existing_real:
    if not confirm:
        print(
            "ERROR: --force 将覆盖已有密钥，已拒绝且未修改文件。"
            "请先备份 deploy/.env 与主密钥；确认后设置 GEN_SECRETS_FORCE_CONFIRM=yes 再执行。",
            file=sys.stderr,
        )
        sys.exit(3)
    if is_real("VAULT_MASTER_KEY_PREVIOUS"):
        print(
            "ERROR: 已存在 VAULT_MASTER_KEY_PREVIOUS，说明上一轮主密钥轮换尚未完成；"
            "请先运行 rotate_master_key 并验证成功、清理旧密钥后再 --force。已拒绝且未修改文件。",
            file=sys.stderr,
        )
        sys.exit(3)

changed: list[str] = []
notes: list[str] = []

# --- POSTGRES_PASSWORD ---
cur = read_value("POSTGRES_PASSWORD")
if is_unset(cur):
    write_value("POSTGRES_PASSWORD", secrets.token_hex(24))
    changed.append("POSTGRES_PASSWORD")
elif force and allow_db_change:
    write_value("POSTGRES_PASSWORD", secrets.token_hex(24))
    changed.append("POSTGRES_PASSWORD")
    notes.append(
        "WARNING: POSTGRES_PASSWORD 已更换；PostgreSQL 角色密码不会自动更新，"
        "必须先在数据库内 ALTER USER 或重建数据卷，否则 backend 将无法连接。"
    )
elif force:
    notes.append(
        "POSTGRES_PASSWORD 已保留：数据库角色密码不会因 .env 覆盖而更新；"
        "如需改密请先在库内 ALTER USER 并同步 .env（或重建数据卷）。"
    )

# --- APP_SECRET_KEY ---
cur = read_value("APP_SECRET_KEY")
if is_unset(cur) or force:
    write_value("APP_SECRET_KEY", secrets.token_hex(32))
    changed.append("APP_SECRET_KEY")
    if force and not is_unset(cur):
        notes.append("APP_SECRET_KEY 已轮换：现有登录会话将全部失效，需要重新登录。")

# --- VAULT_MASTER_KEY ---
cur_master = read_value("VAULT_MASTER_KEY")
cur_version = read_value("VAULT_MASTER_KEY_VERSION")
if force and not is_unset(cur_master):
    old_key = clean_value("VAULT_MASTER_KEY")
    try:
        old_version = int(clean_value("VAULT_MASTER_KEY_VERSION"))
    except ValueError:
        print(
            "ERROR: 现有 VAULT_MASTER_KEY_VERSION 非法，无法安全轮换主密钥；已拒绝且未修改文件。",
            file=sys.stderr,
        )
        sys.exit(3)
    if old_version <= 0:
        print(
            "ERROR: 现有 VAULT_MASTER_KEY_VERSION 必须为正整数；已拒绝且未修改文件。",
            file=sys.stderr,
        )
        sys.exit(3)
    new_key = base64.b64encode(secrets.token_bytes(32)).decode("ascii")
    write_value("VAULT_MASTER_KEY_PREVIOUS", old_key)
    write_value("VAULT_MASTER_KEY_PREVIOUS_VERSION", str(old_version))
    write_value("VAULT_MASTER_KEY", new_key)
    write_value("VAULT_MASTER_KEY_VERSION", str(old_version + 1))
    changed.extend(
        [
            "VAULT_MASTER_KEY",
            "VAULT_MASTER_KEY_VERSION",
            "VAULT_MASTER_KEY_PREVIOUS",
            "VAULT_MASTER_KEY_PREVIOUS_VERSION",
        ]
    )
    notes.append(
        f"VAULT_MASTER_KEY 已轮换为版本 {old_version + 1}，旧密钥保存在 VAULT_MASTER_KEY_PREVIOUS（版本 {old_version}）。"
        "请重启 backend 后运行 rotate_master_key，验证成功并备份新密钥后再移除旧密钥。"
    )
elif is_unset(cur_master):
    write_value("VAULT_MASTER_KEY", base64.b64encode(secrets.token_bytes(32)).decode("ascii"))
    changed.append("VAULT_MASTER_KEY")
    if is_unset(cur_version):
        write_value("VAULT_MASTER_KEY_VERSION", "1")
        changed.append("VAULT_MASTER_KEY_VERSION")
elif is_unset(cur_version):
    write_value("VAULT_MASTER_KEY_VERSION", "1")
    changed.append("VAULT_MASTER_KEY_VERSION")

env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
os.chmod(env_path, 0o600)
print(f"updated {env_path}: {', '.join(changed) if changed else 'no changes (existing non-placeholder values kept)'}")
for note in notes:
    print(f"notice: {note}")
PY

echo "请立即离线备份 deploy/.env 中的 VAULT_MASTER_KEY 与 VAULT_MASTER_KEY_VERSION；丢失主密钥将无法解密保险库与 TOTP 种子。"
echo "请勿把 deploy/.env 提交到 Git。"
