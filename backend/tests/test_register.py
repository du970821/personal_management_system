from __future__ import annotations

import concurrent.futures
import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, update

from .conftest import TEST_EMAIL, new_client

STRONG_PASSWORD = "Register-Pass-2026!"


def test_register_success_creates_user_settings_and_audit(client):
    from app.db import get_session_factory
    from app.models import AuditEvent, RegistrationAttempt, User, UserSettings

    email = "New.User@Example.COM "
    r = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": STRONG_PASSWORD},
    )
    assert r.status_code == 201, r.text
    assert r.headers.get_list("set-cookie") == []
    assert r.headers.get("Cache-Control") == "no-store"
    body = r.json()
    assert body["user"]["email"] == "new.user@example.com"
    assert body["user"]["totp_enabled"] is False
    assert body["user"]["timezone"] == "Asia/Shanghai"
    assert body["user"]["id"]
    assert STRONG_PASSWORD not in r.text

    with get_session_factory()() as db:
        user = db.scalars(select(User).where(User.email == "new.user@example.com")).first()
        assert user is not None
        assert str(user.id) == body["user"]["id"]
        assert user.password_hash != STRONG_PASSWORD
        assert user.password_hash.startswith("$argon2id$")
        assert user.totp_enabled is False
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
        assert STRONG_PASSWORD not in str(audits[0].extra_metadata)
        assert user.password_hash not in str(audits[0].extra_metadata)

    # Registration does not create a session; the new user can immediately log in by password only.
    fresh = new_client(client.app)
    r = fresh.post("/api/v1/auth/login", json={"email": "new.user@example.com", "password": STRONG_PASSWORD})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["mfa_required"] is False
    assert data["user"]["email"] == "new.user@example.com"
    assert data["user"]["totp_enabled"] is False
    assert data["csrf_token"]
    cookies = " ".join(r.headers.get_list("set-cookie"))
    assert "pms_session=" in cookies and "pms_csrf=" in cookies
    r = fresh.get("/api/v1/auth/me")
    assert r.status_code == 200
    assert r.json()["user"]["email"] == "new.user@example.com"


def test_register_duplicate_email_case_and_whitespace(client):
    from app.db import get_session_factory
    from app.models import User

    r = client.post(
        "/api/v1/auth/register",
        json={"email": "dup@example.invalid", "password": STRONG_PASSWORD},
    )
    assert r.status_code == 201
    for variant in ("dup@example.invalid", " DUP@EXAMPLE.INVALID ", "Dup@Example.Invalid"):
        r = client.post(
            "/api/v1/auth/register",
            json={"email": variant, "password": STRONG_PASSWORD},
        )
        assert r.status_code == 409, r.text
        err = r.json()["error"]
        assert err["code"] == "EMAIL_ALREADY_REGISTERED"
        assert err["message"] == "该邮箱已注册"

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

    # A brand new app instance (simulating restart) still sees the persisted rate limit.
    monkeypatch.setenv("REGISTER_WINDOW_MINUTES", "15")
    clear_settings_cache()
    restarted_app = create_app(start_scheduler=False)
    restarted = new_client(restarted_app)
    r = restarted.post("/api/v1/auth/register", json={"email": email, "password": STRONG_PASSWORD})
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "RATE_LIMITED"

    # After the window has elapsed, attempts are allowed again (and still 409 for duplicate email).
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
