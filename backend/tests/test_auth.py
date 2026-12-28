from __future__ import annotations

from .conftest import TEST_EMAIL, TEST_PASSWORD, new_client


def test_password_login_is_single_step_and_sets_cookies(client):
    r = client.get("/api/v1/auth/me")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNAUTHENTICATED"

    r = client.post("/api/v1/auth/login", json={"email": TEST_EMAIL, "password": "wrong-password-12345"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "INVALID_CREDENTIALS"

    r = client.post("/api/v1/auth/login", json={"email": "nobody@example.invalid", "password": "x"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "INVALID_CREDENTIALS"

    r = client.post("/api/v1/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD})
    assert r.status_code == 200
    data = r.json()
    assert data["user"]["email"] == TEST_EMAIL
    assert data["csrf_token"]
    assert data["session"]["step_up_until"] is None
    assert "mfa_required" not in data
    assert "totp_enabled" not in data["user"]
    assert "totp" not in r.text.lower()
    assert r.headers.get("Cache-Control") == "no-store"
    set_cookie = " ".join(r.headers.get_list("set-cookie"))
    assert "pms_session=" in set_cookie and "HttpOnly" in set_cookie and "Secure" in set_cookie
    assert "pms_csrf=" in set_cookie
    assert "pms_mfa" not in set_cookie

    r = client.get("/api/v1/auth/me")
    assert r.status_code == 200
    me = r.json()
    assert me["user"]["email"] == TEST_EMAIL
    assert "mfa_required" not in me
    assert "totp_enabled" not in me["user"]


def test_admin_and_new_user_share_password_login_path(client):
    # Admin (created by init_user) and a freshly registered user both log in with one password step.
    from .conftest import register_user

    register_user(client.app, "new-login@example.invalid")
    c = new_client(client.app)
    r = c.post("/api/v1/auth/login", json={"email": "new-login@example.invalid", "password": "user-correct-horse-battery"})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["email"] == "new-login@example.invalid"

    c2 = new_client(client.app)
    r = c2.post("/api/v1/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["email"] == TEST_EMAIL


def test_retired_totp_endpoint_is_gone(client, authed):
    anon = new_client(client.app)
    r = anon.post("/api/v1/auth/totp/verify", json={"code": "000000"})
    assert r.status_code == 401, r.text
    assert r.json()["error"]["code"] == "UNAUTHENTICATED"
    assert "pms_mfa" not in " ".join(r.headers.get_list("set-cookie"))

    r = authed.post("/api/v1/auth/totp/verify", json={"code": "000000"})
    assert r.status_code == 404, r.text
    assert r.json()["error"]["code"] == "NOT_FOUND"
    assert "pms_mfa" not in " ".join(r.headers.get_list("set-cookie"))

    # No TOTP path is registered on the app.
    assert not any("totp" in getattr(route, "path", "").lower() for route in client.app.routes)


def test_csrf_origin_and_logout_revocation(authed):
    client = authed
    csrf = client.headers["X-CSRF-Token"]

    del client.headers["X-CSRF-Token"]
    r = client.post("/api/v1/brands", json={"name": "NoCsrf"})
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "CSRF_INVALID"

    r = client.post(
        "/api/v1/brands",
        json={"name": "BadOrigin"},
        headers={"X-CSRF-Token": csrf, "Origin": "https://evil.example"},
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "CSRF_INVALID"

    r = client.post(
        "/api/v1/brands",
        json={"name": "GoodBrand"},
        headers={"X-CSRF-Token": csrf, "Origin": "https://testserver"},
    )
    assert r.status_code == 201
    assert "access-control-allow-origin" not in {k.lower() for k in r.headers}

    r = client.post(
        "/api/v1/brands",
        content="name=x",
        headers={"X-CSRF-Token": csrf, "Content-Type": "application/x-www-form-urlencoded"},
    )
    assert r.status_code == 415
    assert r.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"

    cookies = dict(client.cookies)
    client.headers["X-CSRF-Token"] = csrf
    r = client.post("/api/v1/auth/logout")
    assert r.status_code == 204
    assert "pms_mfa" not in " ".join(r.headers.get_list("set-cookie"))
    assert client.get("/api/v1/auth/me").status_code == 401

    replay = client.__class__(client.app, base_url="https://testserver")
    with replay:
        replay.cookies.update(cookies)
        r = replay.get("/api/v1/auth/me")
        assert r.status_code == 401


def test_login_rate_limit(client):
    for _ in range(5):
        r = client.post("/api/v1/auth/login", json={"email": TEST_EMAIL, "password": "wrong-password-123"})
        assert r.status_code == 401
    r = client.post("/api/v1/auth/login", json={"email": TEST_EMAIL, "password": "wrong-password-123"})
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "RATE_LIMITED"
    assert int(r.headers.get("Retry-After", "0")) > 0


def test_register_enabled_and_docs_disabled(client):
    r = client.post("/api/v1/auth/register", json={"email": "x@example.invalid", "password": "x" * 20})
    assert r.status_code == 201
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_step_up_only_password_and_failure_is_400(authed):
    client = authed
    r = client.post("/api/v1/auth/step-up", json={"password": "wrong"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "STEP_UP_FAILED"
    assert client.get("/api/v1/auth/me").status_code == 200
    r = client.post("/api/v1/auth/step-up", json={"password": TEST_PASSWORD})
    assert r.status_code == 200
    assert r.json()["step_up_until"]
    r = client.post("/api/v1/auth/step-up", json={"password": TEST_PASSWORD, "code": "123456"})
    assert r.status_code == 422


def test_security_headers_and_request_id(authed):
    r = authed.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["db"] == "ok"
    assert r.headers.get("X-Request-ID", "").startswith("req_")
    assert authed.get("/api/v1/settings").headers.get("Cache-Control") == "no-store"


def test_admin_pms_local_logs_in_with_password_only(client):
    from app.db import get_session_factory
    from app.models import User
    from app.security.passwords import hash_password

    with get_session_factory()() as db:
        db.add(User(email="admin@pms.local", password_hash=hash_password(TEST_PASSWORD)))
        db.commit()

    c = new_client(client.app)
    r = c.post("/api/v1/auth/login", json={"email": "admin@pms.local", "password": TEST_PASSWORD})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["user"]["email"] == "admin@pms.local"
    assert "totp_enabled" not in data["user"]
    assert "mfa_required" not in data
    assert c.get("/api/v1/auth/me").status_code == 200
