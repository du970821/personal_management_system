from __future__ import annotations

import io
from contextlib import redirect_stdout

import pytest
from sqlalchemy import func, select

from .conftest import TEST_EMAIL


def test_init_user_idempotent_and_seed_demo(client, monkeypatch, tmp_path):
    from app.db import get_session_factory
    from app.models import Brand, User, VaultItem
    from app.scripts import init_user, seed_demo

    # Second init_user run is a no-op
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert init_user.main([]) == 0
    assert "no changes made" in buf.getvalue()

    with get_session_factory()() as db:
        assert db.scalar(select(func.count(User.id))) == 1

    # seed_demo is idempotent and only writes fictional data
    for _ in range(2):
        buf = io.StringIO()
        with redirect_stdout(buf):
            assert seed_demo.main() == 0
    with get_session_factory()() as db:
        assert db.scalar(select(func.count(Brand.id)).where(Brand.name == "演示品牌 Demo Brand")) == 1
        item = db.scalars(select(VaultItem).where(VaultItem.name == "演示 API Key（非真实）")).first()
        assert item is not None
        assert b"PMS-DEMO-NOT-A-REAL-KEY" not in item.ciphertext

    # Demo login still requires TOTP; user email is the configured test address.
    assert TEST_EMAIL == "owner@example.invalid"


def test_init_user_requires_strong_password_first_time(monkeypatch, tmp_path):
    from app.config import clear_settings_cache
    from app.db import get_session_factory
    from app.scripts import init_user

    monkeypatch.setenv("SECRETS_DIR", str(tmp_path / "secrets"))
    monkeypatch.setenv("ADMIN_PASSWORD", "change-me")
    clear_settings_cache()
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert init_user.main([]) == 2
    with get_session_factory()() as db:
        from app.models import User

        assert db.scalar(select(func.count(User.id))) == 0


def test_alembic_downgrade_and_upgrade_roundtrip():
    import os

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect, text

    from app.db import get_engine

    root = os.path.dirname(os.path.dirname(__file__))
    cfg = Config(os.path.join(root, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(root, "alembic"))
    command.downgrade(cfg, "base")
    with get_engine().connect() as conn:
        tables = set(inspect(conn).get_table_names())
    assert "users" not in tables and "vault_items" not in tables
    command.upgrade(cfg, "head")
    with get_engine().connect() as conn:
        tables = set(inspect(conn).get_table_names())
        assert {"users", "vault_items", "reminder_jobs", "notifications", "alembic_version"} <= tables
        ext = conn.execute(text("SELECT count(*) FROM pg_extension WHERE extname = 'pg_trgm'")).scalar()
        assert ext == 1


def test_app_refuses_placeholder_master_key(monkeypatch):
    from app.config import ConfigError, clear_settings_cache
    from app.main import create_app

    monkeypatch.setenv("VAULT_MASTER_KEY", "change-me-vault-master-key")
    clear_settings_cache()
    with pytest.raises(ConfigError):
        create_app(start_scheduler=False)


def _read_env_map(path):
    data = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            data[key.strip()] = value.strip()
    return data


def test_gen_secrets_force_requires_confirmation_and_preserves_data(tmp_path):
    import hashlib
    import os
    import shutil
    import subprocess
    from pathlib import Path

    root = None
    for candidate in [Path(__file__).resolve(), *Path(__file__).resolve().parents]:
        if (candidate / "deploy" / "gen_secrets.sh").is_file():
            root = candidate
            break
    assert root is not None, "deploy/gen_secrets.sh not found"
    script = root / "deploy" / "gen_secrets.sh"
    env_file = tmp_path / ".env"
    shutil.copy(root / "deploy" / ".env.example", env_file)

    env = os.environ.copy()
    for key in (
        "GEN_SECRETS_FORCE_CONFIRM",
        "GEN_SECRETS_CHANGE_POSTGRES_PASSWORD",
        "ENV_FILE",
    ):
        env.pop(key, None)
    env["ENV_FILE"] = str(env_file)

    def run(*args, extra=None):
        run_env = env.copy()
        if extra:
            run_env.update(extra)
        return subprocess.run(
            ["bash", str(script), *args],
            env=run_env,
            capture_output=True,
            text=True,
            check=False,
        )

    first = run()
    assert first.returncode == 0, first.stderr
    assert (env_file.stat().st_mode & 0o777) == 0o600
    initial = _read_env_map(env_file)
    assert initial["POSTGRES_PASSWORD"] and "change-me" not in initial["POSTGRES_PASSWORD"]
    assert initial["APP_SECRET_KEY"] and "change-me" not in initial["APP_SECRET_KEY"]
    assert initial["VAULT_MASTER_KEY"] and "change-me" not in initial["VAULT_MASTER_KEY"]
    assert initial["VAULT_MASTER_KEY_VERSION"] == "1"
    combined = first.stdout + first.stderr
    for key in ("POSTGRES_PASSWORD", "APP_SECRET_KEY", "VAULT_MASTER_KEY"):
        assert initial[key] not in combined

    hash_before = hashlib.sha256(env_file.read_bytes()).hexdigest()
    second = run()
    assert second.returncode == 0, second.stderr
    assert "no changes" in second.stdout
    assert hashlib.sha256(env_file.read_bytes()).hexdigest() == hash_before

    # --force without explicit confirmation must refuse and leave file untouched
    refused = run("--force")
    assert refused.returncode != 0
    assert "FORCE_CONFIRM" in refused.stderr
    assert hashlib.sha256(env_file.read_bytes()).hexdigest() == hash_before

    # Confirmed --force rotates APP_SECRET and VAULT_MASTER_KEY safely, keeping DB password
    rotated = run("--force", extra={"GEN_SECRETS_FORCE_CONFIRM": "yes"})
    assert rotated.returncode == 0, rotated.stderr
    after = _read_env_map(env_file)
    assert after["POSTGRES_PASSWORD"] == initial["POSTGRES_PASSWORD"]
    assert after["APP_SECRET_KEY"] != initial["APP_SECRET_KEY"]
    assert after["VAULT_MASTER_KEY"] != initial["VAULT_MASTER_KEY"]
    assert after["VAULT_MASTER_KEY_PREVIOUS"] == initial["VAULT_MASTER_KEY"]
    assert after["VAULT_MASTER_KEY_PREVIOUS_VERSION"] == "1"
    assert after["VAULT_MASTER_KEY_VERSION"] == "2"
    combined = rotated.stdout + rotated.stderr
    for key in (
        "POSTGRES_PASSWORD",
        "APP_SECRET_KEY",
        "VAULT_MASTER_KEY",
        "VAULT_MASTER_KEY_PREVIOUS",
    ):
        assert after[key] not in combined

    # A second --force must refuse while an unmigrated previous key remains
    hash_before = hashlib.sha256(env_file.read_bytes()).hexdigest()
    refused_again = run("--force", extra={"GEN_SECRETS_FORCE_CONFIRM": "yes"})
    assert refused_again.returncode != 0
    assert "VAULT_MASTER_KEY_PREVIOUS" in refused_again.stderr
    assert hashlib.sha256(env_file.read_bytes()).hexdigest() == hash_before
