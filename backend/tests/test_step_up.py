from __future__ import annotations

from .conftest import DEFAULT_USER_PASSWORD, TEST_PASSWORD, register_user


def test_password_only_step_up_and_vault_access(client):
    a = register_user(client.app, "stepup-a@example.invalid", DEFAULT_USER_PASSWORD)
    r = a.post("/api/v1/auth/step-up", json={"password": DEFAULT_USER_PASSWORD})
    assert r.status_code == 200, r.text
    assert r.json()["step_up_until"]

    r = a.post(
        "/api/v1/vault/items",
        json={"name": "StepUp Item", "item_type": "password", "secret": "secret-value"},
    )
    assert r.status_code == 201, r.text
    item_id = r.json()["id"]
    r = a.post(f"/api/v1/vault/items/{item_id}/reveal")
    assert r.status_code == 200, r.text
    assert r.json()["secret"] == "secret-value"


def test_step_up_wrong_password_is_400_and_keeps_session(client):
    a = register_user(client.app, "stepup-wrong@example.invalid", DEFAULT_USER_PASSWORD)
    r = a.post("/api/v1/auth/step-up", json={"password": "wrong-password-123"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "STEP_UP_FAILED"
    assert a.get("/api/v1/auth/me").status_code == 200
    assert a.get("/api/v1/auth/me").json()["session"]["step_up_until"] is None


def test_step_up_request_validation(client):
    a = register_user(client.app, "stepup-val@example.invalid", DEFAULT_USER_PASSWORD)
    r = a.post("/api/v1/auth/step-up", json={})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"
    r = a.post("/api/v1/auth/step-up", json={"password": DEFAULT_USER_PASSWORD, "code": "123456"})
    assert r.status_code == 422
    r = a.post("/api/v1/auth/step-up", json={"password": "x" * 513})
    assert r.status_code == 422


def test_step_up_rate_limit_after_five_failures(client):
    a = register_user(client.app, "stepup-limit@example.invalid", DEFAULT_USER_PASSWORD)
    for _ in range(5):
        r = a.post("/api/v1/auth/step-up", json={"password": "wrong-password-123"})
        assert r.status_code == 400
    r = a.post("/api/v1/auth/step-up", json={"password": DEFAULT_USER_PASSWORD})
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "RATE_LIMITED"
    assert int(r.headers["Retry-After"]) > 0


def test_admin_step_up_is_same_password_only_path(client, authed):
    admin = authed
    r = admin.post("/api/v1/auth/step-up", json={"password": "wrong-password-123"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "STEP_UP_FAILED"
    assert admin.get("/api/v1/auth/me").status_code == 200
    r = admin.post("/api/v1/auth/step-up", json={"password": TEST_PASSWORD})
    assert r.status_code == 200, r.text
    assert r.json()["step_up_until"]
