from __future__ import annotations

import io
from contextlib import redirect_stdout

import pytest
from sqlalchemy import func, select

from .conftest import TEST_EMAIL, TEST_PASSWORD


def test_init_user_idempotent_and_seed_demo(client, monkeypatch, tmp_path):
    from app.db import get_session_factory
    from app.models import Brand, User, VaultItem
    from app.scripts import init_user, seed_demo

    buf = io.StringIO()
    with redirect_stdout(buf):
        assert init_user.main([]) == 0
    assert "no changes made" in buf.getvalue()

    with get_session_factory()() as db:
        assert db.scalar(select(func.count(User.id))) == 1

    for _ in range(2):
        buf = io.StringIO()
        with redirect_stdout(buf):
            assert seed_demo.main() == 0
    with get_session_factory()() as db:
        assert db.scalar(select(func.count(Brand.id)).where(Brand.name == "演示品牌 Demo Brand")) == 1
        item = db.scalars(select(VaultItem).where(VaultItem.name == "演示 API Key（非真实）")).first()
        assert item is not None
        assert b"PMS-DEMO-NOT-A-REAL-KEY" not in item.ciphertext

    assert TEST_EMAIL == "owner@example.invalid"


def test_init_user_requires_strong_password_first_time(monkeypatch, tmp_path):
    from app.config import clear_settings_cache
    from app.db import get_session_factory
    from app.scripts import init_user

    monkeypatch.setenv("ADMIN_PASSWORD", "change-me")
    clear_settings_cache()
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert init_user.main([]) == 2
    with get_session_factory()() as db:
        from app.models import User

        assert db.scalar(select(func.count(User.id))) == 0


def test_init_user_and_reset_password_reject_reset_totp_flag(monkeypatch):
    from app.config import clear_settings_cache
    from app.scripts import init_user, reset_password

    monkeypatch.setenv("ADMIN_PASSWORD", "change-me")
    clear_settings_cache()
    for module in (init_user, reset_password):
        err = io.StringIO()
        from contextlib import redirect_stderr

        with redirect_stderr(err):
            assert module.main(["--reset-totp"]) == 2
        assert "TOTP 已移除" in err.getvalue()


def test_init_user_creates_admin_when_regular_user_exists(monkeypatch, tmp_path):
    import io
    from contextlib import redirect_stdout

    from sqlalchemy import func, select

    from app.config import clear_settings_cache
    from app.db import get_session_factory
    from app.main import create_app
    from app.models import Brand, User, UserSettings
    from app.scripts import init_user

    from .conftest import DEFAULT_USER_PASSWORD, new_client

    clear_settings_cache()
    app = create_app(start_scheduler=False)
    regular = new_client(app)
    regular_email = "regular-before-init@example.invalid"
    r = regular.post(
        "/api/v1/auth/register",
        json={"email": regular_email, "password": DEFAULT_USER_PASSWORD},
    )
    assert r.status_code == 201, r.text
    r = regular.post(
        "/api/v1/auth/login",
        json={"email": regular_email, "password": DEFAULT_USER_PASSWORD},
    )
    assert r.status_code == 200, r.text
    login_payload = r.json()
    assert "mfa_required" not in login_payload
    regular.headers.update({"X-CSRF-Token": login_payload["csrf_token"]})
    r = regular.post("/api/v1/brands", json={"name": "Regular Brand"})
    assert r.status_code == 201, r.text
    regular_brand_id = r.json()["id"]

    with get_session_factory()() as db:
        reg_user = db.scalars(select(User).where(User.email == regular_email)).first()
        assert reg_user is not None
        reg_id = reg_user.id
        reg_hash = reg_user.password_hash

    buf = io.StringIO()
    with redirect_stdout(buf):
        assert init_user.main([]) == 0
    assert "user created" in buf.getvalue()

    with get_session_factory()() as db:
        assert db.scalar(select(func.count(User.id))) == 2
        admin_user = db.scalars(select(User).where(User.email == TEST_EMAIL)).first()
        assert admin_user is not None
        assert admin_user.id != reg_id
        assert db.get(UserSettings, admin_user.id) is not None
        regular_user = db.get(User, reg_id)
        assert regular_user.email == regular_email
        assert regular_user.password_hash == reg_hash

    r = regular.get("/api/v1/auth/me")
    assert r.status_code == 200, r.text
    r = regular.get("/api/v1/brands")
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 1
    assert r.json()["items"][0]["id"] == regular_brand_id

    # Newly initialized admin logs in with password only and sees no other user's data.
    admin = new_client(app)
    r = admin.post("/api/v1/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD})
    assert r.status_code == 200, r.text
    assert "mfa_required" not in r.json()
    r = admin.get("/api/v1/brands")
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 0

    buf = io.StringIO()
    with redirect_stdout(buf):
        assert init_user.main([]) == 0
    assert "no changes made" in buf.getvalue()
    with get_session_factory()() as db:
        assert db.scalar(select(func.count(User.id))) == 2
        assert db.scalar(select(func.count(Brand.id)).where(Brand.user_id == reg_id)) == 1


def test_seed_demo_only_writes_admin_space_with_regular_users(client):
    from sqlalchemy import func, select

    from app.db import get_session_factory
    from app.models import (
        Asset,
        Brand,
        Document,
        Favorite,
        InsurancePolicy,
        Purchase,
        ReminderJob,
        Subscription,
        Tag,
        Tagging,
        Todo,
        User,
        VaultItem,
        WishlistItem,
    )
    from app.security.crypto import VaultCrypto
    from app.config import get_settings
    from app.scripts import seed_demo

    from .conftest import register_user

    admin = client
    regular = register_user(client.app, "seed-demo-user@example.invalid")
    r = regular.post("/api/v1/brands", json={"name": "Regular Seed Brand"})
    assert r.status_code == 201, r.text
    regular_brand_id = r.json()["id"]
    r = regular.post("/api/v1/tags", json={"name": "Regular Seed Tag", "color": "#409EFF"})
    assert r.status_code == 201, r.text
    regular_tag_id = r.json()["id"]
    r = regular.put(f"/api/v1/favorites/brand/{regular_brand_id}")
    assert r.status_code == 204, r.text

    with get_session_factory()() as db:
        admin_id = db.scalars(select(User).where(User.email == TEST_EMAIL)).first().id
        regular_id = db.scalars(select(User).where(User.email == "seed-demo-user@example.invalid")).first().id
        assert admin_id != regular_id

        scoped_models = (
            Brand,
            Purchase,
            WishlistItem,
            Subscription,
            Asset,
            Document,
            InsurancePolicy,
            Todo,
            Tag,
            Tagging,
            Favorite,
            VaultItem,
        )

        def counts_by_user(uid):
            return {model.__name__: db.scalar(select(func.count()).select_from(model).where(model.user_id == uid)) for model in scoped_models}

        regular_before = counts_by_user(regular_id)
        admin_before = counts_by_user(admin_id)
        assert regular_before["Brand"] == 1
        assert regular_before["Tag"] == 1
        assert regular_before["Favorite"] == 1

    buf = io.StringIO()
    with redirect_stdout(buf):
        assert seed_demo.main() == 0
    assert "demo data ready" in buf.getvalue()

    with get_session_factory()() as db:
        regular_after_first = counts_by_user(regular_id)
        admin_after_first = counts_by_user(admin_id)
        assert regular_after_first == regular_before
        for name, before_count in admin_before.items():
            assert admin_after_first[name] > before_count, name
        assert db.scalar(select(func.count(ReminderJob.id)).where(ReminderJob.user_id == admin_id)) == 0
        assert db.scalar(select(func.count(ReminderJob.id)).where(ReminderJob.user_id == regular_id)) == 0
        assert db.scalar(
            select(func.count(Brand.id)).where(
                Brand.name == "演示品牌 Demo Brand", Brand.user_id == admin_id
            )
        ) == 1
        assert db.scalar(
            select(func.count(Tag.id)).where(Tag.name == "演示", Tag.user_id == admin_id)
        ) == 1
        vault = db.scalars(
            select(VaultItem).where(
                VaultItem.name == "演示 API Key（非真实）", VaultItem.user_id == admin_id
            )
        ).first()
        assert vault is not None
        decrypted_secret, _ = VaultCrypto.from_settings(get_settings()).decrypt_payload(
            item_id=str(vault.id),
            user_id=str(vault.user_id),
            ciphertext=vault.ciphertext,
            nonce=vault.nonce,
            wrapped_dek=vault.wrapped_dek,
            dek_nonce=vault.dek_nonce,
            key_version=vault.key_version,
            payload_version=vault.payload_version,
            alg=vault.alg,
        )
        assert decrypted_secret == "PMS-DEMO-NOT-A-REAL-KEY"
        assert db.scalar(
            select(func.count(Brand.id)).where(
                Brand.name == "演示品牌 Demo Brand", Brand.user_id == regular_id
            )
        ) == 0
        assert db.scalar(
            select(func.count(Tag.id)).where(Tag.name == "演示", Tag.user_id == regular_id)
        ) == 0
        assert db.scalar(
            select(func.count(VaultItem.id)).where(
                VaultItem.name == "演示 API Key（非真实）", VaultItem.user_id == regular_id
            )
        ) == 0
        assert db.get(Brand, regular_brand_id).user_id == regular_id
        assert db.get(Tag, regular_tag_id).user_id == regular_id

    with redirect_stdout(io.StringIO()):
        assert seed_demo.main() == 0
    with get_session_factory()() as db:
        assert counts_by_user(regular_id) == regular_before
        assert counts_by_user(admin_id) == admin_after_first


def test_reset_password_only_affects_target_user_and_prints_no_password(client, authed):
    from sqlalchemy import select

    from app.db import get_session_factory
    from app.models import Session as SessionModel, User
    from app.scripts import reset_password
    from app.security.passwords import verify_password

    from .conftest import (
        DEFAULT_USER_PASSWORD,
        TEST_EMAIL,
        TEST_PASSWORD,
        new_client,
        register_user,
    )

    admin = client
    regular_email = "reset-password-target@example.invalid"
    regular = register_user(client.app, regular_email)
    regular_id = regular.auth_data["user"]["id"]

    regular2 = new_client(client.app)
    r = regular2.post("/api/v1/auth/login", json={"email": regular_email, "password": DEFAULT_USER_PASSWORD})
    assert r.status_code == 200 and "mfa_required" not in r.json()
    regular2.headers.update({"X-CSRF-Token": r.json()["csrf_token"]})

    with get_session_factory()() as db:
        admin_user = db.scalars(select(User).where(User.email == TEST_EMAIL)).first()
        regular_user = db.scalars(select(User).where(User.email == regular_email)).first()
        admin_id = admin_user.id
        old_admin_hash = admin_user.password_hash
        old_regular_hash = regular_user.password_hash
        assert verify_password(old_regular_hash, DEFAULT_USER_PASSWORD)

    buf = io.StringIO()
    with redirect_stdout(buf):
        assert reset_password.main(["--email", regular_email, "--reset-password"]) == 0
    output = buf.getvalue()
    assert "password reset" in output
    assert TEST_PASSWORD not in output

    with get_session_factory()() as db:
        regular_user = db.get(User, regular_id)
        admin_user = db.get(User, admin_id)
        assert regular_user.password_hash != old_regular_hash
        assert verify_password(regular_user.password_hash, TEST_PASSWORD)
        assert not verify_password(regular_user.password_hash, DEFAULT_USER_PASSWORD)
        assert admin_user.password_hash == old_admin_hash

        regular_sessions = db.scalars(
            select(SessionModel).where(SessionModel.user_id == regular_id)
        ).all()
        assert regular_sessions and all(s.revoked_at is not None for s in regular_sessions)
        admin_sessions = db.scalars(
            select(SessionModel).where(
                SessionModel.user_id == admin_id, SessionModel.revoked_at.is_(None)
            )
        ).all()
        assert admin_sessions

    assert admin.get("/api/v1/auth/me").status_code == 200
    assert regular.get("/api/v1/auth/me").status_code == 401
    assert regular2.get("/api/v1/auth/me").status_code == 401

    old_login = new_client(client.app)
    r = old_login.post("/api/v1/auth/login", json={"email": regular_email, "password": DEFAULT_USER_PASSWORD})
    assert r.status_code == 401, r.text
    new_login = new_client(client.app)
    r = new_login.post("/api/v1/auth/login", json={"email": regular_email, "password": TEST_PASSWORD})
    assert r.status_code == 200, r.text
    assert "mfa_required" not in r.json()


def test_reset_password_uses_admin_email_when_no_email_flag(client, authed):
    from sqlalchemy import select

    from app.db import get_session_factory
    from app.models import Session as SessionModel, User
    from app.scripts import reset_password

    from .conftest import TEST_EMAIL, TEST_PASSWORD, new_client

    admin2 = new_client(client.app)
    r = admin2.post("/api/v1/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD})
    assert r.status_code == 200

    buf = io.StringIO()
    with redirect_stdout(buf):
        assert reset_password.main(["--reset-password"]) == 0
    assert TEST_PASSWORD not in buf.getvalue()

    with get_session_factory()() as db:
        user = db.scalars(select(User).where(User.email == TEST_EMAIL)).first()
        sessions = db.scalars(select(SessionModel).where(SessionModel.user_id == user.id)).all()
        assert sessions and all(s.revoked_at is not None for s in sessions)

    assert client.get("/api/v1/auth/me").status_code == 401
    assert admin2.get("/api/v1/auth/me").status_code == 401


def test_rotate_master_key_multi_user_vault_only(client, authed, monkeypatch):
    import base64
    import uuid

    from sqlalchemy import select

    from app.config import clear_settings_cache, get_settings
    from app.db import get_session_factory
    from app.errors import VaultDecryptFailed
    from app.models import VaultItem
    from app.scripts import rotate_master_key
    from app.security.crypto import VaultCrypto

    from .conftest import (
        DEFAULT_USER_PASSWORD,
        TEST_MASTER,
        TEST_PASSWORD,
        register_user,
    )

    admin = client
    r = admin.post("/api/v1/auth/step-up", json={"password": TEST_PASSWORD})
    assert r.status_code == 200, r.text
    r = admin.post(
        "/api/v1/vault/items",
        json={
            "name": "Admin Rotation Item",
            "item_type": "password",
            "secret": "admin-rotation-secret",
        },
    )
    assert r.status_code == 201, r.text
    admin_item_id = r.json()["id"]

    regular_email = "rotate-regular@example.invalid"
    regular = register_user(client.app, regular_email)
    r = regular.post("/api/v1/auth/step-up", json={"password": DEFAULT_USER_PASSWORD})
    assert r.status_code == 200, r.text
    r = regular.post(
        "/api/v1/vault/items",
        json={
            "name": "Regular Rotation Item",
            "item_type": "password",
            "secret": "regular-rotation-secret",
        },
    )
    assert r.status_code == 201, r.text
    regular_item_id = r.json()["id"]

    with get_session_factory()() as db:
        admin_user = db.scalars(select(VaultItem).where(VaultItem.id == admin_item_id)).first()
        regular_user = db.scalars(select(VaultItem).where(VaultItem.id == regular_item_id)).first()
        admin_id, regular_id = admin_user.user_id, regular_user.user_id
        assert admin_id != regular_id

    new_master = base64.b64encode(b"new-master-key-32-bytes-000000!!").decode("ascii")
    monkeypatch.setenv("VAULT_MASTER_KEY", new_master)
    monkeypatch.setenv("VAULT_MASTER_KEY_VERSION", "2")
    monkeypatch.setenv("VAULT_MASTER_KEY_PREVIOUS", TEST_MASTER)
    monkeypatch.setenv("VAULT_MASTER_KEY_PREVIOUS_VERSION", "1")
    clear_settings_cache()

    buf = io.StringIO()
    with redirect_stdout(buf):
        assert rotate_master_key.main([]) == 0
    output = buf.getvalue()
    assert "rewrapped_vault_items=2" in output
    assert "totp" not in output.lower()

    crypto = VaultCrypto.from_settings(get_settings())
    expected_items = {
        uuid.UUID(admin_item_id): (admin_id, "admin-rotation-secret"),
        uuid.UUID(regular_item_id): (regular_id, "regular-rotation-secret"),
    }
    with get_session_factory()() as db:
        for item_id, (expected_user_id, expected_secret) in expected_items.items():
            item = db.get(VaultItem, item_id)
            assert item is not None
            assert item.user_id == expected_user_id
            assert item.key_version == 2
            decrypted_secret, _ = crypto.decrypt_payload(
                item_id=str(item.id),
                user_id=str(item.user_id),
                ciphertext=item.ciphertext,
                nonce=item.nonce,
                wrapped_dek=item.wrapped_dek,
                dek_nonce=item.dek_nonce,
                key_version=item.key_version,
                payload_version=item.payload_version,
                alg=item.alg,
            )
            assert decrypted_secret == expected_secret

        admin_item = db.get(VaultItem, uuid.UUID(admin_item_id))
        with pytest.raises(VaultDecryptFailed):
            crypto.decrypt_payload(
                item_id=str(admin_item.id),
                user_id=str(regular_id),
                ciphertext=admin_item.ciphertext,
                nonce=admin_item.nonce,
                wrapped_dek=admin_item.wrapped_dek,
                dek_nonce=admin_item.dek_nonce,
                key_version=admin_item.key_version,
                payload_version=admin_item.payload_version,
                alg=admin_item.alg,
            )

    monkeypatch.delenv("VAULT_MASTER_KEY_PREVIOUS")
    monkeypatch.delenv("VAULT_MASTER_KEY_PREVIOUS_VERSION")
    clear_settings_cache()
    for authed_client, item_id, expected_secret in (
        (admin, admin_item_id, "admin-rotation-secret"),
        (regular, regular_item_id, "regular-rotation-secret"),
    ):
        r = authed_client.post(f"/api/v1/vault/items/{item_id}/reveal")
        assert r.status_code == 200, r.text
        assert r.json()["secret"] == expected_secret

    assert rotate_master_key.main(["--verify"]) == 0
    assert rotate_master_key.main([]) == 0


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
    example_text = (root / "deploy" / ".env.example").read_text(encoding="utf-8")
    assert "MFA_CHALLENGE_TTL_SECONDS" not in example_text
    assert "TOTP_ISSUER" not in example_text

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

    refused = run("--force")
    assert refused.returncode != 0
    assert "FORCE_CONFIRM" in refused.stderr
    assert hashlib.sha256(env_file.read_bytes()).hexdigest() == hash_before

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

    hash_before = hashlib.sha256(env_file.read_bytes()).hexdigest()
    refused_again = run("--force", extra={"GEN_SECRETS_FORCE_CONFIRM": "yes"})
    assert refused_again.returncode != 0
    assert "VAULT_MASTER_KEY_PREVIOUS" in refused_again.stderr
    assert hashlib.sha256(env_file.read_bytes()).hexdigest() == hash_before
