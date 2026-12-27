from __future__ import annotations

import time

import pyotp

from .conftest import DEFAULT_USER_PASSWORD, TEST_PASSWORD, new_client, register_user


def test_password_only_step_up_for_user_without_totp(client):
    a = register_user(client.app, "stepup-a@example.invalid", DEFAULT_USER_PASSWORD)
    r = a.post("/api/v1/auth/step-up", json={"password": DEFAULT_USER_PASSWORD})
    assert r.status_code == 200, r.text
    assert r.json()["step_up_until"]

    r = a.post("/api/v1/auth/step-up", json={"password": "wrong-password-123"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "STEP_UP_FAILED"

    # New users can use the vault with a password-only step-up (no TOTP code).
    r = a.post(
        "/api/v1/vault/items",
        json={"name": "StepUp Item", "item_type": "password", "secret": "secret-value"},
    )
    assert r.status_code == 201, r.text
    item_id = r.json()["id"]
    r = a.post(f"/api/v1/vault/items/{item_id}/reveal")
    assert r.status_code == 200, r.text
    assert r.json()["secret"] == "secret-value"


def test_step_up_request_validation(client):
    a = register_user(client.app, "stepup-val@example.invalid", DEFAULT_USER_PASSWORD)
    r = a.post("/api/v1/auth/step-up", json={})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"
    r = a.post("/api/v1/auth/step-up", json={"password": DEFAULT_USER_PASSWORD, "code": "12ab"})
    assert r.status_code == 422
    r = a.post("/api/v1/auth/step-up", json={"password": "x" * 513})
    assert r.status_code == 422


def test_admin_step_up_requires_totp_code(client, authed):
    admin = authed
    r = admin.post("/api/v1/auth/step-up", json={"password": TEST_PASSWORD})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "STEP_UP_FAILED"

    r = admin.post("/api/v1/auth/step-up", json={"password": TEST_PASSWORD, "code": "000000"})
    assert r.status_code == 401

    code = pyotp.TOTP(client.test_secret).at(time.time() + 30)
    r = admin.post("/api/v1/auth/step-up", json={"password": TEST_PASSWORD, "code": code})
    assert r.status_code == 200, r.text
    assert r.json()["step_up_until"]


def test_admin_step_up_rate_limit(client, authed):
    admin = authed
    for _ in range(5):
        r = admin.post("/api/v1/auth/step-up", json={"password": "wrong-password-123"})
        assert r.status_code == 401
    r = admin.post("/api/v1/auth/step-up", json={"password": TEST_PASSWORD})
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "RATE_LIMITED"
    assert int(r.headers["Retry-After"]) > 0
