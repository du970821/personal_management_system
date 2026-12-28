from __future__ import annotations

import concurrent.futures
import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, update

from .conftest import TEST_EMAIL, new_client

STRONG_PASSWORD = "Register-Pass-2026!"


def test_register_success_creates_session_user_settings_and_audit(client):
    from app.db import get_session_factory
    from app.models import AuditEvent, RegistrationAttempt, User, UserSettings

    email = "New.User@Example.COM "
    anon = new_client(client.app)
    r = anon.post(
        "/api/v1/auth/register",
        json={"email": email, "password": STRONG_PASSWORD},
    )
    assert r.status_code == 201, r.text
    assert r.headers.get("Cache-Control") == "no-store"
    body = r.json()
    assert body["user"]["email"] == "new.user@example.com"
    assert "totp_enabled" not in body["user"]
    assert "mfa_required" not in body
    assert body["user"]["timezone"] == "Asia/Shanghai"
    assert body["user"]["id"]
    assert body["csrf_token"]
    assert body["session"]["step_up_until"] is None
    assert STRONG_PASSWORD not in r.text
    cookies = " ".join(r.headers.get_list("set-cookie"))
    assert "pms_session=" in cookies and "pms_csrf=" in cookies
    assert "pms_mfa" not in cookies
    assert "totp" not in r.text.lower()

    # Registration directly establishes a usable session.
    assert anon.get("/api/v1/auth/me").status_code == 200
    assert anon.get("/api/v1/auth/me").json()["user"]["email"] == "new.user@example.com"

    with get_session_factory()() as db:
        user = db.scalars(select(User).where(User.email == "new.user@example.com")).first()
        assert user is not None
        assert str(user.id) == body["user"]["id"]
        assert user.password_hash != STRONG_PASSWORD
        assert user.password_hash.startswith("$argon2id$")
        settings = db.get(UserSettings, user.id)
        assert settings is not None
        assert settings.notification_email == "new.user@example.com"
        assert settings.timezone == "Asia/Shanghai"
        assert settings.email_enabled is False
        assert settings.feishu_enabled is False
        assert settings.webhook_enabled is False
        assert list(settings.default_remind_days) == [7, 1, 0]
        attempts = db.scalars(
            select(RegistrationAttempt).where(RegistrationAttempt.email_lower == "new.user@example.com")
        ).all()
        assert len(attempts) == 1 and attempts[0].success is True
        audits = db.scalars(
            select(AuditEvent).where(
                AuditEvent.action == "register", AuditEvent.user_id == user.id
            )
        ).all()
        assert len(audits) == 1
        # Registration does not forge an extra login_success audit.
        logins = db.scalars(
            select(AuditEvent).where(
                AuditEvent.action == "login_success", AuditEvent.user_id == user.id
            )
        ).all()
        assert logins == []
        assert STRONG_PASSWORD not in str(audits[0].extra_metadata)
        assert user.password_hash not in str(audits[0].extra_metadata)

    # A fresh client can also log in immediately with the password.
    fresh = new_client(client.app)
    r = fresh.post("/api/v1/auth/login", json={"email": "new.user@example.com", "password": STRONG_PASSWORD})
    assert r.status_code == 200, r.text
    data = r.json()
    assert "mfa_required" not in data and "totp_enabled" not in data["user"]
    assert data["user"]["email"] == "new.user@example.com"
    assert fresh.get("/api/v1/auth/me").status_code == 200


def test_register_duplicate_email_case_and_whitespace(client):
    from app.db import get_session_factory
    from app.models import User

    r = client.post(
        "/api/v1/auth/register",
        json={"email": "dup@example.invalid", "password": STRONG_PASSWORD},
    )
    assert r.status_code == 201
    for variant in ("dup@example.invalid", " DUP@EXAMPLE.INVALID ", "Dup@Example.Invalid"):
        anon = new_client(client.app)
        r = anon.post(
            "/api/v1/auth/register",
            json={"email": variant, "password": STRONG_PASSWORD},
        )
        assert r.status_code == 409, r.text
        err = r.json()["error"]
        assert err["code"] == "EMAIL_ALREADY_REGISTERED"
        assert err["message"] == "该邮箱已注册"
        assert anon.cookies.get("pms_session") is None
        assert "pms_session=" not in " ".join(r.headers.get_list("set-cookie"))
        assert anon.get("/api/v1/auth/me").status_code == 401

    r = client.post(
        "/api/v1/auth/register",
        json={"email": TEST_EMAIL, "password": STRONG_PASSWORD},
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"

    with get_session_factory()() as db:
        count = db.scalar(select(func.count(User.id)).where(func.lower(User.email) == "dup@example.invalid"))
        assert count == 1


@pytest.mark.parametrize(
    "payload,submitted_password",
    [
        ({"email": "not-an-email", "password": STRONG_PASSWORD}, STRONG_PASSWORD),
        ({"email": "a@b", "password": STRONG_PASSWORD}, STRONG_PASSWORD),
        ({"email": "short-pw@example.invalid", "password": "short"}, "short"),
        ({"email": "blank-pw@example.invalid", "password": "            "}, "            "),
        (
            {"email": "placeholder@example.invalid", "password": "Abcdefgh-change-me-123"},
            "Abcdefgh-change-me-123",
        ),
        ({"email": "long-pw@example.invalid", "password": "a" * 513}, "a" * 513),
        ({"email": "missing-pw@example.invalid"}, None),
        ({"password": STRONG_PASSWORD}, STRONG_PASSWORD),
        ({"email": "extra@example.invalid", "password": STRONG_PASSWORD, "extra": 1}, STRONG_PASSWORD),
    ],
)
def test_register_validation_errors(client, payload, submitted_password):
    from app.db import get_session_factory
    from app.models import User

    r = client.post("/api/v1/auth/register", json=payload)
    assert r.status_code == 422, r.text
    err = r.json()["error"]
    assert err["code"] == "VALIDATION_ERROR"
    assert isinstance(err["details"], list) and err["details"]
    assert all("field" in d and "message" in d for d in err["details"])
    if submitted_password and len(submitted_password) >= 4:
        assert submitted_password not in r.text
    assert "pms_session=" not in " ".join(r.headers.get_list("set-cookie"))
    email = payload.get("email")
    if email:
        with get_session_factory()() as db:
            assert db.scalars(select(User).where(func.lower(User.email) == email.strip().lower())).first() is None


def test_register_rejects_non_json(client):
    r = client.post(
        "/api/v1/auth/register",
        content="email=form@example.invalid&password=Register-Pass-2026!",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert r.status_code == 415
    assert r.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_register_rate_limit_counts_new_and_duplicate_attempts_and_persists(client, monkeypatch):
    from app.config import clear_settings_cache
    from app.db import get_session_factory
    from app.main import create_app
    from app.models import RegistrationAttempt, User

    email = "rate-limited@example.invalid"
    r = client.post("/api/v1/auth/register", json={"email": email, "password": STRONG_PASSWORD})
    assert r.status_code == 201
    for _ in range(4):
        r = client.post("/api/v1/auth/register", json={"email": email, "password": STRONG_PASSWORD})
        assert r.status_code == 409

    r = client.post("/api/v1/auth/register", json={"email": email, "password": STRONG_PASSWORD})
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "RATE_LIMITED"
    assert int(r.headers["Retry-After"]) > 0
    assert r.headers.get("Cache-Control") == "no-store"

    with get_session_factory()() as db:
        rows = db.scalars(
            select(RegistrationAttempt).where(RegistrationAttempt.email_lower == email)
        ).all()
        assert len(rows) == 5
        assert db.scalar(select(func.count(User.id)).where(func.lower(User.email) == email)) == 1

    monkeypatch.setenv("REGISTER_WINDOW_MINUTES", "15")
    clear_settings_cache()
    restarted_app = create_app(start_scheduler=False)
    restarted = new_client(restarted_app)
    r = restarted.post("/api/v1/auth/register", json={"email": email, "password": STRONG_PASSWORD})
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "RATE_LIMITED"

    with get_session_factory()() as db:
        db.execute(
            update(RegistrationAttempt)
            .where(RegistrationAttempt.email_lower == email)
            .values(created_at=datetime.now(timezone.utc) - timedelta(days=1))
        )
        db.commit()
    r = restarted.post("/api/v1/auth/register", json={"email": email, "password": STRONG_PASSWORD})
    assert r.status_code == 409


def test_register_rate_limit_per_ip(client, monkeypatch):
    from app.config import clear_settings_cache

    monkeypatch.setenv("REGISTER_MAX_ATTEMPTS_PER_IP", "3")
    monkeypatch.setenv("REGISTER_MAX_ATTEMPTS_PER_EMAIL", "5")
    clear_settings_cache()
    try:
        for i in range(3):
            r = client.post(
                "/api/v1/auth/register",
                json={"email": f"ip-limit-{i}@example.invalid", "password": STRONG_PASSWORD},
            )
            assert r.status_code == 201, r.text
        r = client.post(
            "/api/v1/auth/register",
            json={"email": "ip-limit-4@example.invalid", "password": STRONG_PASSWORD},
        )
        assert r.status_code == 429
        assert r.json()["error"]["code"] == "RATE_LIMITED"
        assert int(r.headers["Retry-After"]) > 0
    finally:
        clear_settings_cache()


def test_concurrent_duplicate_registration_creates_only_one_user(client):
    from app.db import get_session_factory
    from app.models import User

    email = "concurrent@example.invalid"
    barrier = threading.Barrier(3)

    def submit():
        c = new_client(client.app)
        barrier.wait(timeout=10)
        r = c.post("/api/v1/auth/register", json={"email": email, "password": STRONG_PASSWORD})
        return r.status_code

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        statuses = list(pool.map(lambda _: submit(), range(3)))
    assert sorted(statuses) == [201, 409, 409], statuses
    with get_session_factory()() as db:
        assert db.scalar(select(func.count(User.id)).where(func.lower(User.email) == email)) == 1
