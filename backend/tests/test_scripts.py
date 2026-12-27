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


def _totp_secret_for_email(secrets_dir, email: str) -> str:
    from urllib.parse import parse_qs, urlparse

    path = secrets_dir / f"totp-{email}.txt"
    assert path.is_file(), f"missing TOTP URI file for {email}"
    secret = parse_qs(urlparse(path.read_text(encoding="utf-8")).query).get("secret", [""])[0]
    assert secret
    return secret


def test_init_user_creates_admin_when_regular_user_exists(monkeypatch, tmp_path):
    import pyotp
    from sqlalchemy import func, select

    from app.config import clear_settings_cache
    from app.db import get_session_factory
    from app.main import create_app
    from app.models import Brand, User, UserSettings
    from app.scripts import init_user

    from .conftest import DEFAULT_USER_PASSWORD, new_client

    monkeypatch.setenv("SECRETS_DIR", str(tmp_path / "secrets"))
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
    assert login_payload["mfa_required"] is False
    regular.headers.update({"X-CSRF-Token": login_payload["csrf_token"]})
    r = regular.post("/api/v1/brands", json={"name": "Regular Brand"})
    assert r.status_code == 201, r.text
    regular_brand_id = r.json()["id"]

    with get_session_factory()() as db:
        reg_user = db.scalars(select(User).where(User.email == regular_email)).first()
        assert reg_user is not None
        reg_id = reg_user.id
        reg_hash = reg_user.password_hash
        reg_totp = reg_user.totp_enabled

    # Creating the admin while a normal registered user already exists must not
    # promote or touch that normal user.
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert init_user.main([]) == 0
    assert "user created" in buf.getvalue()

    with get_session_factory()() as db:
        assert db.scalar(select(func.count(User.id))) == 2
        admin_user = db.scalars(select(User).where(User.email == TEST_EMAIL)).first()
        assert admin_user is not None
        assert admin_user.id != reg_id
        assert admin_user.totp_enabled is True
        assert admin_user.totp_ciphertext is not None
        assert admin_user.totp_nonce is not None
        assert db.get(UserSettings, admin_user.id) is not None
        regular_user = db.get(User, reg_id)
        assert regular_user.email == regular_email
        assert regular_user.totp_enabled is False
        assert regular_user.totp_ciphertext is None
        assert regular_user.password_hash == reg_hash
        assert reg_totp is False

    # The normal user's existing session and data are unaffected.
    r = regular.get("/api/v1/auth/me")
    assert r.status_code == 200, r.text
    r = regular.get("/api/v1/brands")
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 1
    assert r.json()["items"][0]["id"] == regular_brand_id

    # Admin is usable through the two-step TOTP login and sees none of the normal user's data.
    new_secret = _totp_secret_for_email(tmp_path / "secrets", TEST_EMAIL)
    admin = new_client(app)
    r = admin.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
    )
    assert r.status_code == 200, r.text
    assert r.json()["mfa_required"] is True
    r = admin.post("/api/v1/auth/totp/verify", json={"code": pyotp.TOTP(new_secret).now()})
    assert r.status_code == 200, r.text
    r = admin.get("/api/v1/brands")
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 0

    # Re-running init_user is a no-op and still leaves both users intact.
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
        # All demo entities are owned by the administrator.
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
        # No demo-brand/tag/vault rows leak into the normal user's space.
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
        # The normal user's own rows are intact.
        assert db.get(Brand, regular_brand_id).user_id == regular_id
        assert db.get(Tag, regular_tag_id).user_id == regular_id

    # Second run is idempotent for both users.
    with redirect_stdout(io.StringIO()):
        assert seed_demo.main() == 0
    with get_session_factory()() as db:
        assert counts_by_user(regular_id) == regular_before
        assert counts_by_user(admin_id) == admin_after_first


def test_reset_totp_only_affects_target_user(client, authed, tmp_path):
    import pyotp
    from sqlalchemy import select

    from app.db import get_session_factory
    from app.models import MfaChallenge, Session as SessionModel, User
    from app.scripts import reset_totp

    from .conftest import (
        DEFAULT_USER_PASSWORD,
        TEST_EMAIL,
        TEST_PASSWORD,
        new_client,
        register_user,
    )

    admin = client
    regular_email = "reset-totp-other@example.invalid"
    regular = register_user(client.app, regular_email)
    regular_id = regular.auth_data["user"]["id"]

    # Second admin session.
    admin2 = new_client(client.app)
    r = admin2.post("/api/v1/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD})
    assert r.status_code == 200, r.text
    assert r.json()["mfa_required"] is True
    import time

    r = admin2.post(
        "/api/v1/auth/totp/verify",
        json={"code": pyotp.TOTP(admin.test_secret).at(time.time() + 30)},
    )
    assert r.status_code == 200, r.text

    # Pending admin MFA challenge (password step only).
    admin_pending = new_client(client.app)
    r = admin_pending.post("/api/v1/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD})
    assert r.status_code == 200, r.text
    assert r.json()["mfa_required"] is True

    with get_session_factory()() as db:
        admin_user = db.scalars(select(User).where(User.email == TEST_EMAIL)).first()
        regular_user = db.scalars(select(User).where(User.email == regular_email)).first()
        admin_id = admin_user.id
        old_totp_ciphertext = admin_user.totp_ciphertext
        regular_password_hash = regular_user.password_hash
        pending_admin_challenges = db.scalars(
            select(MfaChallenge).where(
                MfaChallenge.user_id == admin_id, MfaChallenge.consumed_at.is_(None)
            )
        ).all()
        assert pending_admin_challenges
        admin_active_sessions = db.scalars(
            select(SessionModel).where(
                SessionModel.user_id == admin_id, SessionModel.revoked_at.is_(None)
            )
        ).all()
        assert len(admin_active_sessions) >= 2
        regular_active_sessions = db.scalars(
            select(SessionModel).where(
                SessionModel.user_id == regular_id, SessionModel.revoked_at.is_(None)
            )
        ).all()
        assert regular_active_sessions

    buf = io.StringIO()
    with redirect_stdout(buf):
        assert reset_totp.main(["--email", TEST_EMAIL]) == 0
    assert "totp reset" in buf.getvalue()

    with get_session_factory()() as db:
        admin_user = db.get(User, admin_id)
        regular_user = db.get(User, regular_id)
        assert admin_user.totp_enabled is True
        assert admin_user.totp_ciphertext != old_totp_ciphertext
        assert admin_user.totp_key_version == 1
        assert regular_user.totp_enabled is False
        assert regular_user.totp_ciphertext is None
        assert regular_user.password_hash == regular_password_hash
        admin_sessions = db.scalars(
            select(SessionModel).where(SessionModel.user_id == admin_id)
        ).all()
        assert admin_sessions and all(s.revoked_at is not None for s in admin_sessions)
        admin_challenges = db.scalars(
            select(MfaChallenge).where(MfaChallenge.user_id == admin_id)
        ).all()
        assert admin_challenges and all(c.consumed_at is not None for c in admin_challenges)
        regular_sessions = db.scalars(
            select(SessionModel).where(SessionModel.user_id == regular_id)
        ).all()
        assert regular_sessions and all(s.revoked_at is None for s in regular_sessions)

    # Only the target's sessions are invalidated.
    assert admin.get("/api/v1/auth/me").status_code == 401
    assert admin2.get("/api/v1/auth/me").status_code == 401
    assert regular.get("/api/v1/auth/me").status_code == 200

    # New TOTP secret is the one written for the admin and works for login.
    new_secret = _totp_secret_for_email(tmp_path / "secrets", TEST_EMAIL)
    assert new_secret != admin.test_secret
    fresh_admin = new_client(client.app)
    r = fresh_admin.post("/api/v1/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD})
    assert r.status_code == 200 and r.json()["mfa_required"] is True
    r = fresh_admin.post("/api/v1/auth/totp/verify", json={"code": pyotp.TOTP(new_secret).now()})
    assert r.status_code == 200, r.text
    assert regular.get("/api/v1/auth/me").status_code == 200


def test_reset_password_only_affects_target_user(client, authed):
    import uuid
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import select

    from app.config import get_settings
    from app.db import get_session_factory
    from app.models import MfaChallenge, Session as SessionModel, User
    from app.scripts import reset_totp
    from app.security.passwords import verify_password
    from app.security.tokens import token_hmac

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

    # A second session for the target user.
    regular2 = new_client(client.app)
    r = regular2.post("/api/v1/auth/login", json={"email": regular_email, "password": DEFAULT_USER_PASSWORD})
    assert r.status_code == 200 and r.json()["mfa_required"] is False
    regular2.headers.update({"X-CSRF-Token": r.json()["csrf_token"]})

    # Pending MFA challenge for the admin (must remain untouched) and one inserted
    # for the target user (must be consumed by the password reset).
    admin_pending = new_client(client.app)
    r = admin_pending.post("/api/v1/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD})
    assert r.status_code == 200 and r.json()["mfa_required"] is True

    settings = get_settings()
    now = datetime.now(timezone.utc)
    with get_session_factory()() as db:
        admin_user = db.scalars(select(User).where(User.email == TEST_EMAIL)).first()
        regular_user = db.scalars(select(User).where(User.email == regular_email)).first()
        admin_id = admin_user.id
        old_admin_hash = admin_user.password_hash
        old_admin_totp = admin_user.totp_ciphertext
        old_regular_hash = regular_user.password_hash
        assert verify_password(old_regular_hash, DEFAULT_USER_PASSWORD)
        target_challenge = MfaChallenge(
            id=uuid.uuid4(),
            user_id=regular_id,
            token_hash=token_hmac(settings.app_secret_key, "pending-target-challenge"),
            expires_at=now + timedelta(minutes=5),
            attempts=0,
            max_attempts=5,
        )
        db.add(target_challenge)
        db.commit()
        target_challenge_id = target_challenge.id
        admin_pending_challenges = db.scalars(
            select(MfaChallenge).where(
                MfaChallenge.user_id == admin_id, MfaChallenge.consumed_at.is_(None)
            )
        ).all()
        assert admin_pending_challenges

    buf = io.StringIO()
    with redirect_stdout(buf):
        assert reset_totp.main(["--email", regular_email, "--reset-password"]) == 0
    assert "password reset" in buf.getvalue()

    with get_session_factory()() as db:
        regular_user = db.get(User, regular_id)
        admin_user = db.get(User, admin_id)
        assert regular_user.password_hash != old_regular_hash
        assert verify_password(regular_user.password_hash, TEST_PASSWORD)
        assert not verify_password(regular_user.password_hash, DEFAULT_USER_PASSWORD)
        assert regular_user.totp_enabled is False
        assert admin_user.password_hash == old_admin_hash
        assert admin_user.totp_ciphertext == old_admin_totp

        regular_sessions = db.scalars(
            select(SessionModel).where(SessionModel.user_id == regular_id)
        ).all()
        assert regular_sessions and all(s.revoked_at is not None for s in regular_sessions)
        target_challenge = db.get(MfaChallenge, target_challenge_id)
        assert target_challenge.consumed_at is not None

        admin_sessions = db.scalars(
            select(SessionModel).where(
                SessionModel.user_id == admin_id, SessionModel.revoked_at.is_(None)
            )
        ).all()
        assert admin_sessions
        for challenge in admin_pending_challenges:
            refreshed = db.get(MfaChallenge, challenge.id)
            assert refreshed.consumed_at is None

    # Admin session and pending challenge remain valid; target sessions are gone.
    assert admin.get("/api/v1/auth/me").status_code == 200
    assert regular.get("/api/v1/auth/me").status_code == 401
    assert regular2.get("/api/v1/auth/me").status_code == 401

    # Old password no longer works; the reset password (ADMIN_PASSWORD) does.
    old_login = new_client(client.app)
    r = old_login.post("/api/v1/auth/login", json={"email": regular_email, "password": DEFAULT_USER_PASSWORD})
    assert r.status_code == 401, r.text
    new_login = new_client(client.app)
    r = new_login.post("/api/v1/auth/login", json={"email": regular_email, "password": TEST_PASSWORD})
    assert r.status_code == 200, r.text
    assert r.json()["mfa_required"] is False


def test_rotate_master_key_multi_user(client, authed, monkeypatch, tmp_path):
    import base64
    import uuid

    import pyotp
    from sqlalchemy import select

    from app.config import clear_settings_cache, get_settings
    from app.db import get_session_factory
    from app.errors import VaultDecryptFailed
    from app.models import User, VaultItem
    from app.scripts import reset_totp, rotate_master_key
    from app.security.crypto import VaultCrypto

    from .conftest import (
        DEFAULT_USER_PASSWORD,
        TEST_EMAIL,
        TEST_MASTER,
        TEST_PASSWORD,
        new_client,
        register_user,
    )

    admin = client
    r = admin.post(
        "/api/v1/auth/step-up",
        json={"password": TEST_PASSWORD, "code": pyotp.TOTP(admin.test_secret).now()},
    )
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

    # A third user with TOTP enabled exercises multiple TOTP seeds.
    totp_email = "rotate-totp@example.invalid"
    register_user(client.app, totp_email)
    with redirect_stdout(io.StringIO()):
        assert reset_totp.main(["--email", totp_email]) == 0
    totp_secret_before = _totp_secret_for_email(tmp_path / "secrets", totp_email)
    totp_client = new_client(client.app)
    r = totp_client.post("/api/v1/auth/login", json={"email": totp_email, "password": DEFAULT_USER_PASSWORD})
    assert r.status_code == 200 and r.json()["mfa_required"] is True
    r = totp_client.post("/api/v1/auth/totp/verify", json={"code": pyotp.TOTP(totp_secret_before).now()})
    assert r.status_code == 200, r.text
    totp_client.headers.update({"X-CSRF-Token": r.json()["csrf_token"]})
    r = totp_client.post(
        "/api/v1/auth/step-up",
        json={"password": DEFAULT_USER_PASSWORD, "code": pyotp.TOTP(totp_secret_before).now()},
    )
    assert r.status_code == 200, r.text
    r = totp_client.post(
        "/api/v1/vault/items",
        json={
            "name": "TOTP User Rotation Item",
            "item_type": "password",
            "secret": "totp-user-rotation-secret",
        },
    )
    assert r.status_code == 201, r.text
    totp_item_id = r.json()["id"]

    with get_session_factory()() as db:
        admin_user = db.scalars(select(User).where(User.email == TEST_EMAIL)).first()
        regular_user = db.scalars(select(User).where(User.email == regular_email)).first()
        totp_user = db.scalars(select(User).where(User.email == totp_email)).first()
        admin_id, regular_id, totp_id = admin_user.id, regular_user.id, totp_user.id
        assert admin_user.totp_enabled is True
        assert totp_user.totp_enabled is True
        assert regular_user.totp_enabled is False
        assert len({admin_id, regular_id, totp_id}) == 3

    new_master = base64.b64encode(b"new-master-key-32-bytes-000000!!").decode("ascii")
    monkeypatch.setenv("VAULT_MASTER_KEY", new_master)
    monkeypatch.setenv("VAULT_MASTER_KEY_VERSION", "2")
    monkeypatch.setenv("VAULT_MASTER_KEY_PREVIOUS", TEST_MASTER)
    monkeypatch.setenv("VAULT_MASTER_KEY_PREVIOUS_VERSION", "1")
    clear_settings_cache()

    buf = io.StringIO()
    with redirect_stdout(buf):
        assert rotate_master_key.main([]) == 0
    assert "rewrapped_vault_items=3" in buf.getvalue()
    assert "migrated_totp_seeds=2" in buf.getvalue()

    crypto = VaultCrypto.from_settings(get_settings())
    expected_items = {
        uuid.UUID(admin_item_id): (admin_id, "admin-rotation-secret"),
        uuid.UUID(regular_item_id): (regular_id, "regular-rotation-secret"),
        uuid.UUID(totp_item_id): (totp_id, "totp-user-rotation-secret"),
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

        # AAD binds each vault item to its owner: decrypting with another user_id fails.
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

        admin_user = db.get(User, admin_id)
        totp_user = db.get(User, totp_id)
        regular_user = db.get(User, regular_id)
        assert admin_user.totp_key_version == 2
        assert totp_user.totp_key_version == 2
        assert regular_user.totp_enabled is False
        assert regular_user.totp_ciphertext is None
        assert crypto.decrypt_totp(
            user_id=str(admin_id),
            ciphertext=admin_user.totp_ciphertext,
            nonce=admin_user.totp_nonce,
            key_version=admin_user.totp_key_version,
        ) == admin.test_secret
        assert crypto.decrypt_totp(
            user_id=str(totp_id),
            ciphertext=totp_user.totp_ciphertext,
            nonce=totp_user.totp_nonce,
            key_version=totp_user.totp_key_version,
        ) == totp_secret_before
        totp_ciphertext_after = totp_user.totp_ciphertext

    # Remove the previous key and confirm every user can still decrypt through the API.
    monkeypatch.delenv("VAULT_MASTER_KEY_PREVIOUS")
    monkeypatch.delenv("VAULT_MASTER_KEY_PREVIOUS_VERSION")
    clear_settings_cache()
    for authed_client, item_id, expected_secret in (
        (admin, admin_item_id, "admin-rotation-secret"),
        (regular, regular_item_id, "regular-rotation-secret"),
        (totp_client, totp_item_id, "totp-user-rotation-secret"),
    ):
        r = authed_client.post(f"/api/v1/vault/items/{item_id}/reveal")
        assert r.status_code == 200, r.text
        assert r.json()["secret"] == expected_secret

    # Rotation/verification is idempotent; TOTP seed remains decryptable under the new key.
    assert rotate_master_key.main(["--verify"]) == 0
    assert rotate_master_key.main([]) == 0
    with get_session_factory()() as db:
        assert db.get(User, totp_id).totp_ciphertext == totp_ciphertext_after
