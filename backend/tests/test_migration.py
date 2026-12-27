from __future__ import annotations

import io
import os
import uuid
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta, timezone

import pyotp
import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as OrmSession

from .conftest import TEST_EMAIL, TEST_PASSWORD, new_client

ROOT = os.path.dirname(os.path.dirname(__file__))


def _cfg():
    from alembic.config import Config

    cfg = Config(os.path.join(ROOT, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(ROOT, "alembic"))
    return cfg


def _reset_to(rev: str) -> None:
    from alembic import command

    from app.config import clear_settings_cache
    from app.db import get_engine

    clear_settings_cache()
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    command.upgrade(_cfg(), rev)


def _seed_legacy(monkeypatch, tmp_path) -> dict:
    """Insert a complete v1 (single-user) database snapshot before upgrade."""
    from app import schema_v1 as s1
    from app.config import clear_settings_cache, get_settings
    from app.db import get_engine
    from app.security.crypto import VaultCrypto
    from app.security.passwords import hash_password
    from app.security.totp import generate_secret

    monkeypatch.setenv("SECRETS_DIR", str(tmp_path / "secrets"))
    clear_settings_cache()
    settings = get_settings()
    crypto = VaultCrypto.from_settings(settings)
    now = datetime.now(timezone.utc)
    admin_id = uuid.UUID("11111111-1111-4111-8111-111111111111")
    totp_secret = generate_secret()
    totp_ct, totp_nonce, totp_version = crypto.encrypt_totp(
        user_id=str(admin_id), secret_b32=totp_secret
    )
    password_hash = hash_password(TEST_PASSWORD)
    brand_id = uuid.uuid4()
    purchase_id = uuid.uuid4()
    wishlist_id = uuid.uuid4()
    sub_id = uuid.uuid4()
    asset_id = uuid.uuid4()
    doc_id = uuid.uuid4()
    ins_id = uuid.uuid4()
    todo_id = uuid.uuid4()
    tag_id = uuid.uuid4()
    job_id = uuid.uuid4()
    notification_id = uuid.uuid4()
    vault_id = uuid.uuid4()
    enc = crypto.encrypt_payload(
        item_id=str(vault_id),
        user_id=str(admin_id),
        secret="Legacy vault secret",
        note="Legacy vault note",
    )

    with OrmSession(get_engine()) as db:
        db.add(
            s1.User(
                id=admin_id,
                email=TEST_EMAIL,
                password_hash=password_hash,
                totp_ciphertext=totp_ct,
                totp_nonce=totp_nonce,
                totp_key_version=totp_version,
                totp_enabled=True,
                totp_last_used_step=None,
            )
        )
        db.flush()
        db.add(
            s1.UserSettings(
                user_id=admin_id,
                timezone="Asia/Shanghai",
                notification_email=TEST_EMAIL,
                email_enabled=False,
                feishu_enabled=False,
                webhook_enabled=False,
                default_remind_days=[7, 1, 0],
            )
        )
        db.add(
            s1.Brand(
                id=brand_id,
                name="Legacy Brand",
                notes="legacy notes",
                price_min=10,
                price_max=20,
                currency="CNY",
            )
        )
        db.flush()
        db.add(s1.BrandStore(brand_id=brand_id, label="Legacy Store", url="https://example.invalid/legacy"))
        db.add(s1.SizeProfile(brand_id=brand_id, category="top", size_label="M", fit="true_to_size"))
        db.add(
            s1.Purchase(
                id=purchase_id,
                brand_id=brand_id,
                item_name="Legacy Shirt",
                category="top",
                size_label="M",
                price=15,
                currency="CNY",
                purchased_at=date.today() - timedelta(days=10),
            )
        )
        db.add(
            s1.WishlistItem(
                id=wishlist_id,
                brand_id=brand_id,
                name="Legacy Wishlist",
                category="outerwear",
            )
        )
        db.add(
            s1.Subscription(
                id=sub_id,
                service_name="Legacy Sub",
                amount=8,
                currency="CNY",
                billing_cycle="monthly",
                next_renewal_date=date.today() + timedelta(days=3),
            )
        )
        db.flush()
        db.add(
            s1.SubscriptionRenewal(
                subscription_id=sub_id,
                previous_renewal_date=date.today() - timedelta(days=27),
                next_renewal_date=date.today() + timedelta(days=3),
                amount=8,
            )
        )
        db.add(s1.Asset(id=asset_id, name="Legacy Laptop", status="in_use"))
        db.add(s1.Document(id=doc_id, name="Legacy Passport", doc_type="passport"))
        db.add(s1.InsurancePolicy(id=ins_id, name="Legacy Insurance"))
        db.add(s1.Todo(id=todo_id, title="Legacy Todo", status="open"))
        db.add(s1.Tag(id=tag_id, name="Legacy Tag", color="#409EFF"))
        db.add(s1.Tagging(tag_id=tag_id, entity_type="brand", entity_id=brand_id))
        db.add(s1.Favorite(entity_type="brand", entity_id=brand_id))
        db.add(
            s1.VaultItem(
                id=vault_id,
                user_id=admin_id,
                name="Legacy Vault",
                item_type="password",
                has_note=enc.has_note,
                ciphertext=enc.ciphertext,
                nonce=enc.nonce,
                wrapped_dek=enc.wrapped_dek,
                dek_nonce=enc.dek_nonce,
                key_version=enc.key_version,
                alg="AES-256-GCM",
                payload_version=1,
            )
        )
        db.add(
            s1.ReminderJob(
                id=job_id,
                user_id=admin_id,
                source_type="subscription",
                source_id=sub_id,
                title="Legacy Reminder",
                body="legacy body",
                link="/subscriptions",
                channel="in_app",
                dedupe_key="legacy-dedupe-key",
                scheduled_at=now,
                status="pending",
                attempts=0,
                max_attempts=5,
                next_attempt_at=now,
            )
        )
        db.flush()
        db.add(
            s1.Notification(
                id=notification_id,
                user_id=admin_id,
                reminder_job_id=job_id,
                type="reminder",
                title="Legacy Notification",
                body="legacy notification body",
            )
        )
        db.commit()

    return {
        "admin_id": admin_id,
        "totp_secret": totp_secret,
        "password_hash": password_hash,
        "totp_ciphertext": totp_ct,
        "totp_nonce": totp_nonce,
        "totp_version": totp_version,
        "vault": {
            "id": vault_id,
            "ciphertext": enc.ciphertext,
            "nonce": enc.nonce,
            "wrapped_dek": enc.wrapped_dek,
            "dek_nonce": enc.dek_nonce,
            "key_version": enc.key_version,
        },
        "ids": {
            "brand": brand_id,
            "purchase": purchase_id,
            "wishlist": wishlist_id,
            "subscription": sub_id,
            "asset": asset_id,
            "document": doc_id,
            "insurance": ins_id,
            "todo": todo_id,
            "tag": tag_id,
            "vault": vault_id,
            "job": job_id,
            "notification": notification_id,
        },
    }


def test_upgrade_from_v1_backfills_admin_and_preserves_secrets(client, monkeypatch, tmp_path):
    from alembic import command

    from app.db import get_engine
    from app.main import create_app
    from app.models import (
        Asset,
        Brand,
        Document,
        Favorite,
        InsurancePolicy,
        Notification,
        Purchase,
        RegistrationAttempt,
        ReminderJob,
        Subscription,
        Tag,
        Tagging,
        Todo,
        User,
        VaultItem,
        WishlistItem,
    )

    _reset_to("0001_initial")
    legacy = _seed_legacy(monkeypatch, tmp_path)
    command.upgrade(_cfg(), "head")
    engine = get_engine()
    admin_id = legacy["admin_id"]

    with OrmSession(engine) as db:
        for model in (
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
        ):
            rows = db.scalars(select(model)).all()
            assert rows, model.__name__
            assert all(row.user_id == admin_id for row in rows), model.__name__

        user = db.get(User, admin_id)
        assert user is not None
        assert user.email == TEST_EMAIL
        assert user.password_hash == legacy["password_hash"]
        assert user.totp_ciphertext == legacy["totp_ciphertext"]
        assert user.totp_nonce == legacy["totp_nonce"]
        assert user.totp_key_version == legacy["totp_version"]
        assert user.totp_enabled is True

        vault = db.get(VaultItem, legacy["vault"]["id"])
        assert vault is not None and vault.user_id == admin_id
        assert vault.ciphertext == legacy["vault"]["ciphertext"]
        assert vault.nonce == legacy["vault"]["nonce"]
        assert vault.wrapped_dek == legacy["vault"]["wrapped_dek"]
        assert vault.dek_nonce == legacy["vault"]["dek_nonce"]
        assert vault.key_version == legacy["vault"]["key_version"]

        job = db.get(ReminderJob, legacy["ids"]["job"])
        assert job.title == "Legacy Reminder" and job.user_id == admin_id
        note = db.get(Notification, legacy["ids"]["notification"])
        assert note.title == "Legacy Notification" and note.user_id == admin_id
        assert db.scalar(select(RegistrationAttempt)) is None

    inspector = inspect(engine)
    assert "registration_attempts" in inspector.get_table_names()
    assert "uq_brands_user_lower_name" in {i["name"] for i in inspector.get_indexes("brands")}
    assert "uq_tags_user_lower_name" in {i["name"] for i in inspector.get_indexes("tags")}
    assert "uq_reminder_jobs_user_dedupe" in {
        c["name"] for c in inspector.get_unique_constraints("reminder_jobs")
    }
    assert inspector.get_pk_constraint("favorites")["constrained_columns"] == [
        "user_id",
        "entity_type",
        "entity_id",
    ]

    # Per-user uniqueness: another user can reuse the legacy brand/tag names, admin cannot duplicate them.
    from app.db import get_session_factory
    from app.models import UserSettings

    other_id = uuid.uuid4()
    with get_session_factory()() as db:
        db.add(User(id=other_id, email="other@example.invalid", password_hash="x", totp_enabled=False))
        db.flush()
        db.add(UserSettings(user_id=other_id, timezone="Asia/Shanghai", notification_email="other@example.invalid"))
        db.add(Brand(user_id=other_id, name="Legacy Brand", currency="CNY"))
        db.add(Tag(user_id=other_id, name="Legacy Tag", color="#409EFF"))
        db.commit()
        with pytest.raises(IntegrityError):
            db.add(Brand(user_id=admin_id, name="legacy brand", currency="CNY"))
            db.commit()
        db.rollback()

    # Admin can still log in with TOTP, step-up, reveal the legacy vault item and list legacy reminders/settings.
    app = create_app(start_scheduler=False)
    c = new_client(app)
    r = c.post("/api/v1/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD})
    assert r.status_code == 200 and r.json()["mfa_required"] is True
    code = pyotp.TOTP(legacy["totp_secret"]).now()
    r = c.post("/api/v1/auth/totp/verify", json={"code": code})
    assert r.status_code == 200, r.text
    c.headers.update({"X-CSRF-Token": r.json()["csrf_token"]})
    assert r.json()["user"]["id"] == str(admin_id)
    assert r.json()["user"]["totp_enabled"] is True
    assert c.get("/api/v1/settings").json()["vault"]["item_count"] == 1
    assert c.get("/api/v1/brands").json()["total"] == 1
    assert c.get("/api/v1/reminders").json()["total"] == 1
    assert c.get("/api/v1/notifications").json()["total"] == 1
    r = c.post("/api/v1/auth/step-up", json={"password": TEST_PASSWORD, "code": code})
    assert r.status_code == 200, r.text
    r = c.post(f"/api/v1/vault/items/{legacy['vault']['id']}/reveal")
    assert r.status_code == 200, r.text
    assert r.json()["secret"] == "Legacy vault secret"
    assert r.json()["note"] == "Legacy vault note"


def test_fresh_upgrade_and_init_user(monkeypatch, tmp_path):
    from alembic import command

    from app.db import get_session_factory
    from app.models import User
    from app.scripts import init_user

    _reset_to("base")
    command.upgrade(_cfg(), "head")
    with get_session_factory()() as db:
        assert db.query(User).count() == 0
    monkeypatch.setenv("SECRETS_DIR", str(tmp_path / "secrets"))
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert init_user.main([]) == 0
    with get_session_factory()() as db:
        user = db.scalars(select(User)).first()
        assert user is not None
        assert user.email == TEST_EMAIL
        assert user.totp_enabled is True


def test_upgrade_fails_closed_when_zero_users_but_legacy_data(client, monkeypatch, tmp_path):
    from alembic import command

    from app import schema_v1 as s1
    from app.db import get_engine
    from app.models import User

    _reset_to("0001_initial")
    with OrmSession(get_engine()) as db:
        db.add(s1.Brand(name="Orphan Brand", currency="CNY"))
        db.commit()
    try:
        with pytest.raises(Exception):
            command.upgrade(_cfg(), "head")
        with get_engine().connect() as conn:
            version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
            assert version == "0001_initial"
            columns = {c["name"] for c in inspect(conn).get_columns("brands")}
            assert "user_id" not in columns
    finally:
        _reset_to("head")
    with get_engine().connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0002_multi_user"
    _ = (User,)


def test_upgrade_fails_closed_when_multiple_users(client, monkeypatch, tmp_path):
    from alembic import command

    from app import schema_v1 as s1
    from app.db import get_engine
    from app.security.passwords import hash_password

    _reset_to("0001_initial")
    with OrmSession(get_engine()) as db:
        db.add(s1.User(email="one@example.invalid", password_hash=hash_password("Strong-Password-1")))
        db.add(s1.User(email="two@example.invalid", password_hash=hash_password("Strong-Password-2")))
        db.commit()
    try:
        with pytest.raises(Exception):
            command.upgrade(_cfg(), "head")
        with get_engine().connect() as conn:
            assert (
                conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                == "0001_initial"
            )
    finally:
        _reset_to("head")
    with get_engine().connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0002_multi_user"
