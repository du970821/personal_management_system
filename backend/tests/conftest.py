from __future__ import annotations

import base64
import io
import os
from contextlib import redirect_stdout

import pytest

TEST_MASTER = base64.b64encode(b"0123456789abcdef0123456789abcdef").decode("ascii")
TEST_SECRET = "a" * 64
TEST_EMAIL = "owner@example.invalid"
TEST_PASSWORD = "correct-horse-battery-staple"

DEFAULT_ENV = {
    "APP_SECRET_KEY": TEST_SECRET,
    "VAULT_MASTER_KEY": TEST_MASTER,
    "VAULT_MASTER_KEY_VERSION": "1",
    "PUBLIC_HOST": "testserver",
    "PUBLIC_PORT": "18080",
    "PUBLIC_URL": "https://testserver",
    "TRUSTED_HOSTS": "testserver,127.0.0.1,localhost",
    "ADMIN_EMAIL": TEST_EMAIL,
    "ADMIN_PASSWORD": TEST_PASSWORD,
    "SCHEDULER_ENABLED": "false",
    "ENABLE_DOCS": "false",
    "TESTING": "1",
}


def _set_env(monkeypatch=None):
    for key, value in DEFAULT_ENV.items():
        if monkeypatch is not None:
            monkeypatch.setenv(key, value)
        else:
            os.environ.setdefault(key, value)


@pytest.fixture(scope="session", autouse=True)
def _session_db():
    _set_env()
    from app.config import clear_settings_cache
    from app.db import get_engine, reset_engine
    import app.models  # noqa: F401
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    clear_settings_cache()
    reset_engine()
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    cfg = Config(str(os.path.join(os.path.dirname(os.path.dirname(__file__)), "alembic.ini")))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(os.path.dirname(__file__)), "alembic"))
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def _clean_db(_session_db, monkeypatch, tmp_path):
    from sqlalchemy import text
    from app.config import clear_settings_cache
    from app.db import Base, get_engine
    import app.models  # noqa: F401

    _set_env(monkeypatch)
    # Reset optional channel config for each test.
    for key in (
        "SMTP_HOST",
        "SMTP_FROM",
        "FEISHU_WEBHOOK_URL",
        "FEISHU_WEBHOOK_SECRET",
        "WEBHOOK_URL",
        "WEBHOOK_SECRET",
        "SCHEDULER_ENABLED",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    clear_settings_cache()
    table_names = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {table_names} RESTART IDENTITY CASCADE"))
    yield
    clear_settings_cache()


@pytest.fixture
def client(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from app.config import clear_settings_cache
    from app.main import create_app
    from app.scripts import init_user

    clear_settings_cache()
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = init_user.main([])
    assert code == 0
    app = create_app(start_scheduler=False)
    with TestClient(app, base_url="https://testserver") as c:
        c.test_email = TEST_EMAIL
        c.test_password = TEST_PASSWORD
        yield c


@pytest.fixture
def authed(client):
    r = client.post("/api/v1/auth/login", json={"email": client.test_email, "password": client.test_password})
    assert r.status_code == 200, r.text
    data = r.json()
    assert "mfa_required" not in data and "totp_enabled" not in data["user"]
    client.headers.update({"X-CSRF-Token": data["csrf_token"]})
    client.auth_data = data
    return client


def login_user(client):
    r = client.post("/api/v1/auth/login", json={"email": client.test_email, "password": client.test_password})
    assert r.status_code == 200, r.text
    data = r.json()
    assert "mfa_required" not in data and "totp_enabled" not in data["user"]
    client.headers.update({"X-CSRF-Token": data["csrf_token"]})
    client.auth_data = data
    return client


DEFAULT_USER_PASSWORD = "user-correct-horse-battery"


def new_client(app):
    from fastapi.testclient import TestClient

    return TestClient(app, base_url="https://testserver")


def register_user(app, email: str, password: str = DEFAULT_USER_PASSWORD):
    """Register and keep the session returned by the 201 response (direct login)."""
    client = new_client(app)
    r = client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    data = r.json()
    assert "mfa_required" not in data and "totp_enabled" not in data["user"]
    client.headers.update({"X-CSRF-Token": data["csrf_token"]})
    client.auth_data = data
    client.test_email = email
    client.test_password = password
    return client
