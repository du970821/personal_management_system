from __future__ import annotations

import time

import pyotp
from sqlalchemy import func, select

from .conftest import DEFAULT_USER_PASSWORD, TEST_EMAIL, TEST_PASSWORD, new_client, register_user

NEW_PASSWORD = "Changed-Pass-2026!"
ADMIN_NEW_PASSWORD = "Admin-Changed-Pass-2026!"


def _login(client, email: str, password: str):
    c = new_client(client.app)
    r = c.post("/api/v1/auth/login", json={"email": email, "password": password})
    return c, r


def test_change_password_success_revokes_other_sessions(client):
    from app.db import get_session_factory
    from app.models import AuditEvent, User, Session as SessionModel

    a = register_user(client.app, "cp-a@example.invalid", DEFAULT_USER_PASSWORD)
    b, r = _login(client, "cp-a@example.invalid", DEFAULT_USER_PASSWORD)
    assert r.status_code == 200 and r.json()["mfa_required"] is False
    assert b.get("/api/v1/auth/me").status_code == 200

    r = a.post("/api/v1/auth/step-up", json={"password": DEFAULT_USER_PASSWORD})
    assert r.status_code == 200, r.text
    me = a.get("/api/v1/auth/me").json()
    assert me["session"]["step_up_until"] is not None

    r = a.post(
        "/api/v1/auth/change-password",
        json={"current_password": DEFAULT_USER_PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"changed": True, "revoked_other_sessions": 1}
    assert NEW_PASSWORD not in r.text and DEFAULT_USER_PASSWORD not in r.text

    me = a.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["session"]["step_up_until"] is None
    assert b.get("/api/v1/auth/me").status_code == 401
    assert b.get("/api/v1/auth/me").json()["error"]["code"] == "UNAUTHENTICATED"

    _, old_login = _login(client, "cp-a@example.invalid", DEFAULT_USER_PASSWORD)
    assert old_login.status_code == 401
    assert old_login.json()["error"]["code"] == "INVALID_CREDENTIALS"
    new_client_login, new_login = _login(client, "cp-a@example.invalid", NEW_PASSWORD)
    assert new_login.status_code == 200
    assert new_login.json()["mfa_required"] is False
    assert new_client_login.get("/api/v1/auth/me").status_code == 200

    with get_session_factory()() as db:
        user = db.scalars(select(User).where(User.email == "cp-a@example.invalid")).first()
        assert user is not None
        audits = db.scalars(
            select(AuditEvent).where(
                AuditEvent.action == "password_changed", AuditEvent.user_id == user.id
            )
        ).all()
        assert len(audits) == 1
        assert audits[0].extra_metadata.get("revoked_sessions") == 1
        assert NEW_PASSWORD not in str(audits[0].extra_metadata)
        assert DEFAULT_USER_PASSWORD not in str(audits[0].extra_metadata)
        assert user.password_hash not in str(audits[0].extra_metadata)
        revoked = db.scalars(
            select(SessionModel).where(
                SessionModel.user_id == user.id, SessionModel.revoked_at.is_not(None)
            )
        ).all()
        assert len(revoked) == 1


def test_change_password_wrong_current_is_400_without_side_effects(client):
    from app.db import get_session_factory
    from app.models import AuditEvent, User

    a = register_user(client.app, "cp-wrong@example.invalid", DEFAULT_USER_PASSWORD)
    b, r = _login(client, "cp-wrong@example.invalid", DEFAULT_USER_PASSWORD)
    assert r.status_code == 200
    assert a.post("/api/v1/auth/step-up", json={"password": DEFAULT_USER_PASSWORD}).status_code == 200

    with get_session_factory()() as db:
        user = db.scalars(select(User).where(User.email == "cp-wrong@example.invalid")).first()
        assert user is not None
        hash_before = user.password_hash

    r = a.post(
        "/api/v1/auth/change-password",
        json={"current_password": "wrong-current-password", "new_password": NEW_PASSWORD},
    )
    assert r.status_code == 400, r.text
    err = r.json()["error"]
    assert err["code"] == "INVALID_CURRENT_PASSWORD"
    assert err["message"] == "当前密码不正确"

    me = a.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["session"]["step_up_until"] is not None
    assert b.get("/api/v1/auth/me").status_code == 200
    _, old_login = _login(client, "cp-wrong@example.invalid", DEFAULT_USER_PASSWORD)
    assert old_login.status_code == 200

    with get_session_factory()() as db:
        user = db.scalars(select(User).where(User.email == "cp-wrong@example.invalid")).first()
        assert user.password_hash == hash_before
        failed = db.scalars(
            select(AuditEvent).where(
                AuditEvent.action == "change_password_failed", AuditEvent.user_id == user.id
            )
        ).all()
        assert len(failed) == 1
        assert NEW_PASSWORD not in str(failed[0].extra_metadata)


def test_change_password_validation_csrf_and_origin(client):
    from app.db import get_session_factory
    from app.models import User

    unauthenticated = new_client(client.app)
    r = unauthenticated.post(
        "/api/v1/auth/change-password",
        json={"current_password": DEFAULT_USER_PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNAUTHENTICATED"

    a = register_user(client.app, "cp-val@example.invalid", DEFAULT_USER_PASSWORD)
    csrf = a.headers["X-CSRF-Token"]
    with get_session_factory()() as db:
        hash_before = db.scalars(select(User).where(User.email == "cp-val@example.invalid")).first().password_hash

    del a.headers["X-CSRF-Token"]
    r = a.post(
        "/api/v1/auth/change-password",
        json={"current_password": DEFAULT_USER_PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "CSRF_INVALID"
    a.headers["X-CSRF-Token"] = csrf

    r = a.post(
        "/api/v1/auth/change-password",
        json={"current_password": DEFAULT_USER_PASSWORD, "new_password": NEW_PASSWORD},
        headers={"Origin": "https://evil.example"},
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "CSRF_INVALID"

    for payload, field in [
        ({"current_password": DEFAULT_USER_PASSWORD, "new_password": "short"}, "new_password"),
        ({"current_password": DEFAULT_USER_PASSWORD, "new_password": "            "}, "new_password"),
        (
            {"current_password": DEFAULT_USER_PASSWORD, "new_password": "Change-Me-123456"},
            "new_password",
        ),
        ({"current_password": DEFAULT_USER_PASSWORD, "new_password": "a" * 513}, "new_password"),
        ({"current_password": DEFAULT_USER_PASSWORD}, "new_password"),
        (
            {"current_password": DEFAULT_USER_PASSWORD, "new_password": NEW_PASSWORD, "extra": 1},
            "extra",
        ),
        ({"current_password": "", "new_password": NEW_PASSWORD}, "current_password"),
    ]:
        r = a.post("/api/v1/auth/change-password", json=payload)
        assert r.status_code == 422, r.text
        err = r.json()["error"]
        assert err["code"] == "VALIDATION_ERROR"
        fields = {d["field"] for d in err["details"]}
        assert field in fields or any(f.startswith(field) for f in fields), (payload, fields)
        if "new_password" in payload:
            assert payload["new_password"] not in r.text

    r = a.post(
        "/api/v1/auth/change-password",
        json={"current_password": DEFAULT_USER_PASSWORD, "new_password": DEFAULT_USER_PASSWORD},
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "PASSWORD_UNCHANGED"

    r = a.post(
        "/api/v1/auth/change-password",
        content="current_password=x&new_password=y",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert r.status_code == 415

    with get_session_factory()() as db:
        user = db.scalars(select(User).where(User.email == "cp-val@example.invalid")).first()
        assert user.password_hash == hash_before


def test_change_password_failure_rate_limit(client):
    from app.db import get_session_factory
    from app.models import AuditEvent, User

    a = register_user(client.app, "cp-limit@example.invalid", DEFAULT_USER_PASSWORD)
    for _ in range(5):
        r = a.post(
            "/api/v1/auth/change-password",
            json={"current_password": "wrong-current-password", "new_password": NEW_PASSWORD},
        )
        assert r.status_code == 400
    r = a.post(
        "/api/v1/auth/change-password",
        json={"current_password": DEFAULT_USER_PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "RATE_LIMITED"
    assert int(r.headers["Retry-After"]) > 0

    # Current session remains valid and password was not changed.
    assert a.get("/api/v1/auth/me").status_code == 200
    _, login = _login(client, "cp-limit@example.invalid", DEFAULT_USER_PASSWORD)
    assert login.status_code == 200

    with get_session_factory()() as db:
        user = db.scalars(select(User).where(User.email == "cp-limit@example.invalid")).first()
        failed = db.scalars(
            select(AuditEvent).where(
                AuditEvent.action == "change_password_failed", AuditEvent.user_id == user.id
            )
        ).all()
        assert len(failed) == 5


def test_admin_change_password_preserves_totp(client, authed):
    admin = authed
    csrf = admin.headers["X-CSRF-Token"]
    r = admin.post(
        "/api/v1/auth/change-password",
        json={"current_password": TEST_PASSWORD, "new_password": ADMIN_NEW_PASSWORD},
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"changed": True, "revoked_other_sessions": 0}
    assert admin.get("/api/v1/auth/me").status_code == 200
    assert admin.get("/api/v1/auth/me").json()["user"]["totp_enabled"] is True
    assert admin.headers["X-CSRF-Token"] == csrf

    _, old_login = _login(client, TEST_EMAIL, TEST_PASSWORD)
    assert old_login.status_code == 401

    other, login = _login(client, TEST_EMAIL, ADMIN_NEW_PASSWORD)
    assert login.status_code == 200
    data = login.json()
    assert data["mfa_required"] is True
    assert "pms_session" not in " ".join(login.headers.get_list("set-cookie"))
    code = pyotp.TOTP(client.test_secret).at(time.time() + 30)
    r = other.post("/api/v1/auth/totp/verify", json={"code": code})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["totp_enabled"] is True
    assert r.json()["user"]["email"] == TEST_EMAIL

    # Admin step-up still requires the TOTP code with the new password.
    r = admin.post("/api/v1/auth/step-up", json={"password": ADMIN_NEW_PASSWORD})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "STEP_UP_FAILED"


def test_change_password_invalidates_pending_mfa_challenges(client, authed):
    admin = authed
    challenger = new_client(client.app)
    r = challenger.post(
        "/api/v1/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD}
    )
    assert r.status_code == 200
    assert r.json()["mfa_required"] is True
    assert "pms_mfa=" in " ".join(r.headers.get_list("set-cookie"))

    r = admin.post(
        "/api/v1/auth/change-password",
        json={"current_password": TEST_PASSWORD, "new_password": ADMIN_NEW_PASSWORD},
    )
    assert r.status_code == 200, r.text

    r = challenger.post("/api/v1/auth/totp/verify", json={"code": "000000"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "MFA_CHALLENGE_INVALID"

    _, login = _login(client, TEST_EMAIL, TEST_PASSWORD)
    assert login.status_code == 401
