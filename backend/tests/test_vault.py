from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone

import pyotp
import pytest
from sqlalchemy import select

from .conftest import TEST_MASTER, TEST_PASSWORD

CANARY = "PMS_CANARY_VAULT_SECRET_DO_NOT_USE_7f3a"


def _step_up(client):
    code = pyotp.TOTP(client.test_secret).now()
    r = client.post("/api/v1/auth/step-up", json={"password": TEST_PASSWORD, "code": code})
    assert r.status_code == 200, r.text


def _create_vault(client, name="Canary Item", secret=CANARY, note="canary note"):
    r = client.post(
        "/api/v1/vault/items",
        json={
            "name": name,
            "item_type": "api_key",
            "account_label": "acct",
            "url": "https://example.invalid",
            "secret": secret,
            "note": note,
        },
    )
    return r


def test_vault_requires_step_up_and_encrypts(authed):
    client = authed
    r = _create_vault(client)
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "STEP_UP_REQUIRED"

    _step_up(client)
    r = _create_vault(client)
    assert r.status_code == 201, r.text
    item = r.json()
    item_id = item["id"]
    assert item["has_note"] is True
    assert "secret" not in item and "ciphertext" not in item
    assert CANARY not in r.text

    # DB stores ciphertext only
    from app.db import get_session_factory
    from app.models import AuditEvent, VaultItem

    with get_session_factory()() as db:
        row = db.scalars(select(VaultItem).where(VaultItem.id == item_id)).first()
        assert row is not None
        assert CANARY.encode() not in row.ciphertext
        assert CANARY.encode() not in row.wrapped_dek
        assert CANARY.encode() not in row.nonce
        assert row.alg == "AES-256-GCM"
        assert row.key_version == 1

    # List/detail never include secret or ciphertext
    r = client.get("/api/v1/vault/items")
    assert r.status_code == 200
    assert CANARY not in r.text
    r = client.get(f"/api/v1/vault/items/{item_id}")
    assert r.status_code == 200
    assert CANARY not in r.text

    # Reveal succeeds with step-up, no-store, audit contains no canary
    r = client.post(f"/api/v1/vault/items/{item_id}/reveal")
    assert r.status_code == 200, r.text
    assert r.headers.get("Cache-Control") == "no-store"
    assert r.json()["secret"] == CANARY
    assert r.json()["auto_hide_seconds"] == 30
    assert r.json()["note"] == "canary note"

    with get_session_factory()() as db:
        events = db.scalars(select(AuditEvent).where(AuditEvent.action == "vault_reveal")).all()
        assert events
        for event in events:
            assert CANARY not in str(event.extra_metadata)

    # Explicit null on non-nullable metadata fields returns 422, not 500.
    for payload in ({"item_type": None}, {"name": None}):
        r = client.patch(f"/api/v1/vault/items/{item_id}", json=payload)
        assert r.status_code == 422, r.text
        assert r.json()["error"]["code"] == "VALIDATION_ERROR"

    # Metadata-only update does not require step-up, encrypted update does.
    with get_session_factory()() as db:
        from app.models import Session as SessionModel

        sess = db.scalars(select(SessionModel).order_by(SessionModel.created_at.desc())).first()
        sess.step_up_until = datetime.now(timezone.utc) - timedelta(seconds=5)
        db.commit()
    r = client.patch(f"/api/v1/vault/items/{item_id}", json={"name": "Renamed metadata"})
    assert r.status_code == 200, r.text
    r = client.patch(f"/api/v1/vault/items/{item_id}", json={"secret": "new-secret"})
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "STEP_UP_REQUIRED"
    r = client.post(f"/api/v1/vault/items/{item_id}/reveal")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "STEP_UP_REQUIRED"

    # Delete requires step-up too
    r = client.delete(f"/api/v1/vault/items/{item_id}")
    assert r.status_code == 403


def test_vault_tamper_fails_closed_and_error_does_not_echo(authed):
    client = authed
    _step_up(client)
    item_id = _create_vault(client).json()["id"]

    from app.db import get_session_factory
    from app.models import AuditEvent, VaultItem

    with get_session_factory()() as db:
        row = db.scalars(select(VaultItem).where(VaultItem.id == item_id)).first()
        raw = bytearray(row.ciphertext)
        raw[-1] ^= 0xFF
        row.ciphertext = bytes(raw)
        db.commit()

    r = client.post(f"/api/v1/vault/items/{item_id}/reveal")
    assert r.status_code == 500
    body = r.json()
    assert body["error"]["code"] == "VAULT_DECRYPT_FAILED"
    assert CANARY not in r.text
    assert CANARY not in str(body)

    with get_session_factory()() as db:
        failed = db.scalars(select(AuditEvent).where(AuditEvent.action == "vault_reveal_failed")).all()
        assert failed
        assert CANARY not in str(failed[-1].extra_metadata)


def test_export_whitelist_and_no_vault_secret(authed):
    client = authed
    _step_up(client)
    _create_vault(client, name="Export Canary", secret=CANARY, note="export note")

    r = client.post("/api/v1/export", json={"include_vault_metadata": False})
    assert r.status_code == 200
    assert "attachment" in r.headers.get("Content-Disposition", "")
    assert r.headers.get("Cache-Control") == "no-store"
    body = r.json()
    assert "vault" not in body
    text = r.text
    for forbidden in (CANARY, "password_hash", "ciphertext", "wrapped_dek", "totp_ciphertext", "audit_events"):
        assert forbidden not in text
    assert "brands" in body["data"] and "settings" in body["data"]

    r = client.post("/api/v1/export", json={"include_vault_metadata": True})
    assert r.status_code == 200
    body = r.json()
    assert body["vault"]["metadata"][0]["name"] == "Export Canary"
    assert "secret" not in body["vault"]["metadata"][0]
    assert "note" not in body["vault"]["metadata"][0]
    assert CANARY not in r.text

    # GET /export is not allowed
    assert client.get("/api/v1/export").status_code == 405


def test_master_key_rotation_rewraps_vault_and_totp(authed, monkeypatch):
    client = authed
    _step_up(client)
    item_id = _create_vault(client, secret=CANARY).json()["id"]

    from app.config import clear_settings_cache, get_settings
    from app.db import get_session_factory
    from app.models import User, VaultItem
    from app.scripts import rotate_master_key

    new_master = base64.b64encode(b"new-master-key-32-bytes-000000!!").decode("ascii")
    monkeypatch.setenv("VAULT_MASTER_KEY", new_master)
    monkeypatch.setenv("VAULT_MASTER_KEY_VERSION", "2")
    monkeypatch.setenv("VAULT_MASTER_KEY_PREVIOUS", TEST_MASTER)
    monkeypatch.setenv("VAULT_MASTER_KEY_PREVIOUS_VERSION", "1")
    clear_settings_cache()
    assert rotate_master_key.main([]) == 0

    with get_session_factory()() as db:
        item = db.scalars(select(VaultItem).where(VaultItem.id == item_id)).first()
        assert item.key_version == 2
        user = db.scalars(select(User)).first()
        assert user.totp_key_version == 2

    # Reveal works under new key (via the same active session), and TOTP can be verified with re-encrypted seed.
    r = client.post(f"/api/v1/vault/items/{item_id}/reveal")
    assert r.status_code == 200
    assert r.json()["secret"] == CANARY

    # Remove old key and verify still works
    monkeypatch.delenv("VAULT_MASTER_KEY_PREVIOUS")
    monkeypatch.delenv("VAULT_MASTER_KEY_PREVIOUS_VERSION")
    clear_settings_cache()
    r = client.post(f"/api/v1/vault/items/{item_id}/reveal")
    assert r.status_code == 200
    assert r.json()["secret"] == CANARY

    # Idempotent rerun of rotation/verify
    assert rotate_master_key.main(["--verify"]) == 0
    assert rotate_master_key.main([]) == 0
    # Settings shows key version and entry count
    r = client.get("/api/v1/settings")
    assert r.json()["vault"]["key_version"] == 2
    assert 2 in r.json()["vault"]["available_versions"]
    assert r.json()["vault"]["item_count"] == 1


def test_vault_master_key_validation(monkeypatch):
    from app.config import ConfigError, decode_master_key, Settings

    for bad in ("", "change-me", "short", "z" * 64):
        with pytest.raises(ConfigError):
            decode_master_key(bad)
    assert len(decode_master_key(base64.b64encode(b"x" * 32).decode())) == 32
    assert len(decode_master_key("a" * 64)) == 32
    with pytest.raises(ConfigError):
        Settings(vault_master_key="change-me", app_secret_key="b" * 64).validate_runtime_secrets()
    with pytest.raises(ConfigError):
        Settings(vault_master_key=TEST_MASTER, app_secret_key="short").validate_runtime_secrets()


def test_vault_rate_limit_and_404(authed):
    client = authed
    _step_up(client)
    r = client.post("/api/v1/vault/items/00000000-0000-0000-0000-000000000000/reveal")
    assert r.status_code == 404
    # 30 reveals/minute limit: use missing IDs to count attempts? attempts are recorded before item lookup.
    for _ in range(30):
        client.post("/api/v1/vault/items/00000000-0000-0000-0000-000000000000/reveal")
    r = client.post("/api/v1/vault/items/00000000-0000-0000-0000-000000000000/reveal")
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "RATE_LIMITED"
    assert r.headers.get("Retry-After")
