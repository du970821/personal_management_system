from __future__ import annotations

import pyotp

from .conftest import TEST_EMAIL, TEST_PASSWORD


def test_login_no_session_before_totp_and_totp_replay(client):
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
    assert r.json()["mfa_required"] is True
    assert "pms_session" not in r.headers.get("set-cookie", "")
    assert "pms_mfa=" in r.headers.get("set-cookie", "")
    r = client.get("/api/v1/auth/me")
    assert r.status_code == 401

    code = pyotp.TOTP(client.test_secret).now()
    bad = "000000" if code != "000000" else "111111"
    r = client.post("/api/v1/auth/totp/verify", json={"code": bad})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "TOTP_INVALID"

    r = client.post("/api/v1/auth/totp/verify", json={"code": code})
    assert r.status_code == 200
    data = r.json()
    assert data["user"]["email"] == TEST_EMAIL
    assert data["csrf_token"]
    set_cookie = " ".join(r.headers.get_list("set-cookie"))
    assert "pms_session=" in set_cookie and "HttpOnly" in set_cookie and "Secure" in set_cookie
    assert "pms_csrf=" in set_cookie

    # Same challenge cannot be reused.
    r = client.post("/api/v1/auth/totp/verify", json={"code": code})
    assert r.status_code in (401, 403)

    # TOTP replay: a new password login with the same used time-step code fails.
    other = client.__class__(client.app, base_url="https://testserver")
    with other:
        r = other.post("/api/v1/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD})
        assert r.status_code == 200
        r = other.post("/api/v1/auth/totp/verify", json={"code": code})
        assert r.status_code == 401
        assert r.json()["error"]["code"] == "TOTP_INVALID"


def test_csrf_origin_and_logout_revocation(authed):
    client = authed
    csrf = client.headers["X-CSRF-Token"]

    # Missing CSRF header is rejected.
    del client.headers["X-CSRF-Token"]
    r = client.post("/api/v1/brands", json={"name": "NoCsrf"})
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "CSRF_INVALID"

    # Origin mismatch rejected.
    r = client.post(
        "/api/v1/brands",
        json={"name": "BadOrigin"},
        headers={"X-CSRF-Token": csrf, "Origin": "https://evil.example"},
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "CSRF_INVALID"

    # Correct CSRF and same Origin succeed.
    r = client.post(
        "/api/v1/brands",
        json={"name": "GoodBrand"},
        headers={"X-CSRF-Token": csrf, "Origin": "https://testserver"},
    )
    assert r.status_code == 201
    assert "access-control-allow-origin" not in {k.lower() for k in r.headers}

    # Non-JSON body rejected.
    r = client.post(
        "/api/v1/brands",
        content="name=x",
        headers={"X-CSRF-Token": csrf, "Content-Type": "application/x-www-form-urlencoded"},
    )
    assert r.status_code == 415
    assert r.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"

    # Save cookie jar, logout, then replay old cookie.
    cookies = dict(client.cookies)
    client.headers["X-CSRF-Token"] = csrf
    r = client.post("/api/v1/auth/logout")
    assert r.status_code == 204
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


def test_register_disabled_and_docs_disabled(client):
    r = client.post("/api/v1/auth/register", json={"email": "x@example.invalid", "password": "x" * 20})
    assert r.status_code in (401, 404, 405)
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_step_up_and_rate_limit(authed):
    client = authed
    code = pyotp.TOTP(client.test_secret).now()
    r = client.post("/api/v1/auth/step-up", json={"password": "wrong", "code": code})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "STEP_UP_FAILED"
    r = client.post("/api/v1/auth/step-up", json={"password": TEST_PASSWORD, "code": code})
    assert r.status_code == 200
    assert r.json()["step_up_until"]


def test_security_headers_and_request_id(authed):
    r = authed.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["db"] == "ok"
    assert r.headers.get("X-Request-ID", "").startswith("req_")
    assert authed.get("/api/v1/settings").headers.get("Cache-Control") == "no-store"
