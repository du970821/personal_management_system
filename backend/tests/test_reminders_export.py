from __future__ import annotations

import base64
import hashlib
import hmac
import json
import threading
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest


class _Handler(BaseHTTPRequestHandler):
    def _handle(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)
        self.server.requests.append(
            {"path": self.path, "headers": dict(self.headers), "body": body}
        )
        status = self.server.response_status
        payload = b'{"code":0,"StatusCode":0,"msg":"ok"}'
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_POST = _handle

    def log_message(self, *args):
        return


@pytest.fixture
def fake_http():
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    server.requests = []
    server.response_status = 200
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def test_settings_channel_config_and_test_send(authed, monkeypatch, fake_http):
    client = authed
    r = client.get("/api/v1/settings")
    assert r.status_code == 200
    data = r.json()
    assert data["channels"]["smtp"]["configured"] is False
    assert data["channels"]["feishu"]["configured"] is False
    assert data["channels"]["webhook"]["configured"] is False
    assert data["vault"]["key_version"] == 1

    # Enabling unconfigured channel rejected
    r = client.patch("/api/v1/settings", json={"webhook_enabled": True})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "CHANNEL_NOT_CONFIGURED"
    r = client.post("/api/v1/reminders/test", json={"channel": "webhook"})
    assert r.status_code == 409
    r = client.patch("/api/v1/settings", json={"timezone": "Not/A_Zone"})
    assert r.status_code == 422

    # Configure webhook with signature and test sending
    secret = "demo-webhook-secret"
    monkeypatch.setenv("WEBHOOK_URL", f"http://127.0.0.1:{fake_http.server_port}/hook")
    monkeypatch.setenv("WEBHOOK_SECRET", secret)
    from app.config import clear_settings_cache

    clear_settings_cache()
    r = client.patch("/api/v1/settings", json={"webhook_enabled": True, "timezone": "UTC"})
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/reminders/test", json={"channel": "webhook"})
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True
    assert len(fake_http.requests) == 1
    req = fake_http.requests[0]
    payload = json.loads(req["body"].decode())
    assert payload["event"] == "pms.test"
    assert secret not in r.text
    ts = req["headers"]["X-PMS-Timestamp"]
    expected = hmac.new(secret.encode(), ts.encode() + b"." + req["body"], hashlib.sha256).hexdigest()
    assert req["headers"]["X-PMS-Signature"] == f"sha256={expected}"

    # Feishu with signature
    feishu_secret = "demo-feishu-secret"
    monkeypatch.setenv("FEISHU_WEBHOOK_URL", f"http://127.0.0.1:{fake_http.server_port}/feishu")
    monkeypatch.setenv("FEISHU_WEBHOOK_SECRET", feishu_secret)
    clear_settings_cache()
    r = client.patch("/api/v1/settings", json={"feishu_enabled": True})
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/reminders/test", json={"channel": "feishu"})
    assert r.status_code == 200, r.text
    req = fake_http.requests[-1]
    payload = json.loads(req["body"].decode())
    assert payload["msg_type"] == "text"
    ts = payload["timestamp"]
    expected_sign = base64.b64encode(
        hmac.new(f"{ts}\n{feishu_secret}".encode(), digestmod=hashlib.sha256).digest()
    ).decode()
    assert payload["sign"] == expected_sign
    assert feishu_secret not in r.text

    # Failure returns 502 with safe message
    fake_http.response_status = 500
    r = client.post("/api/v1/reminders/test", json={"channel": "feishu"})
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "REMINDER_DELIVERY_FAILED"
    assert feishu_secret not in r.text
    assert "http" not in r.json()["error"]["message"].lower() or "飞书" in r.json()["error"]["message"]

    # Test rate limit: 5/min total; we made 3, do 2 more then expect 429
    fake_http.response_status = 200
    for _ in range(2):
        client.post("/api/v1/reminders/test", json={"channel": "webhook"})
    r = client.post("/api/v1/reminders/test", json={"channel": "webhook"})
    assert r.status_code == 429
    assert r.headers.get("Retry-After")


def test_reminder_generation_latest_rule_and_in_app_notification(authed):
    client = authed
    due = date.today() + timedelta(days=3)
    r = client.post(
        "/api/v1/subscriptions",
        json={
            "service_name": "Reminder Sub",
            "amount": "9.99",
            "billing_cycle": "monthly",
            "next_renewal_date": due.isoformat(),
            "remind_days": [7, 1, 0],
        },
    )
    assert r.status_code == 201, r.text
    sub_id = r.json()["id"]

    from app.config import get_settings
    from app.services.reminder_service import run_once

    created, delivered = run_once(get_settings(), force_no_lock=True)
    assert created >= 1
    assert delivered >= 1
    created2, delivered2 = run_once(get_settings(), force_no_lock=True)
    assert created2 == 0
    assert delivered2 == 0

    r = client.get("/api/v1/notifications")
    assert r.status_code == 200
    assert r.json()["total"] == 1
    notification = r.json()["items"][0]
    assert "Reminder Sub" in notification["title"]
    assert notification["read_at"] is None
    # 提醒深链必须使用前端现有列表路由（不再指向不存在的 /subscriptions/<id>）
    assert notification["link"] == f"/subscriptions?highlight={sub_id}"
    assert f"https://testserver/subscriptions?highlight={sub_id}" in notification["body"]

    r = client.get("/api/v1/reminders")
    assert r.status_code == 200
    assert r.json()["total"] == 1
    job = r.json()["items"][0]
    assert job["channel"] == "in_app"
    assert job["status"] == "sent"
    assert job["link"] == f"/subscriptions?highlight={sub_id}"

    # Mark read and unread count
    r = client.post(f"/api/v1/notifications/{notification['id']}/read")
    assert r.status_code == 200
    assert client.get("/api/v1/notifications/unread-count").json()["count"] == 0
    r = client.post("/api/v1/notifications/read-all")
    assert r.json()["updated"] == 0


def test_reminder_failure_retry_flow(authed, monkeypatch, fake_http):
    client = authed
    monkeypatch.setenv("WEBHOOK_URL", f"http://127.0.0.1:{fake_http.server_port}/hook")
    monkeypatch.setenv("REMINDER_MAX_ATTEMPTS", "1")
    from app.config import clear_settings_cache, get_settings

    clear_settings_cache()
    r = client.patch("/api/v1/settings", json={"webhook_enabled": True, "timezone": "UTC"})
    assert r.status_code == 200, r.text

    fake_http.response_status = 500
    due = date.today() + timedelta(days=2)
    r = client.post(
        "/api/v1/subscriptions",
        json={
            "service_name": "Failing Sub",
            "amount": "1.00",
            "billing_cycle": "monthly",
            "next_renewal_date": due.isoformat(),
            "remind_days": [7],
        },
    )
    assert r.status_code == 201, r.text

    from app.services.reminder_service import run_once

    run_once(get_settings(), force_no_lock=True)
    run_once(get_settings(), force_no_lock=True)
    # 外发 webhook 链路也必须使用可访问的列表页深链（绝对地址）
    assert fake_http.requests
    sent_payload = json.loads(fake_http.requests[0]["body"].decode())
    assert sent_payload["link"].startswith("https://testserver/subscriptions?highlight=")
    r = client.get("/api/v1/reminders", params={"status": "failed"})
    assert r.status_code == 200
    failed = [j for j in r.json()["items"] if j["channel"] == "webhook"]
    assert failed, r.text
    job = failed[0]
    assert job["attempts"] == 1
    assert job["max_attempts"] == 1
    assert job["last_error"]

    # Retry success path
    fake_http.response_status = 200
    r = client.post(f"/api/v1/reminders/{job['id']}/retry")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "pending"
    assert r.json()["attempts"] == 0
    run_once(get_settings(), force_no_lock=True)
    r = client.get("/api/v1/reminders", params={"status": "sent"})
    assert any(j["id"] == job["id"] for j in r.json()["items"])

    # Sent job cannot be retried
    r = client.post(f"/api/v1/reminders/{job['id']}/retry")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "REMINDER_NOT_RETRYABLE"


def test_dashboard_and_export_basic(authed):
    client = authed
    client.post("/api/v1/todos", json={"title": "Dashboard Todo", "due_at": "2026-12-31T00:00:00Z"})
    r = client.get("/api/v1/dashboard")
    assert r.status_code == 200
    data = r.json()
    assert data["counts"]["open_todos"] == 1
    assert "upcoming" in data and "recent" in data
    r = client.post("/api/v1/export", json={})
    assert r.status_code == 200
    r = client.get("/api/v1/search", params={"q": "Dashboard"})
    assert r.status_code == 200
    assert r.json()["total"] == 1


def test_todo_reminder_link_uses_existing_route(authed):
    client = authed
    r = client.post(
        "/api/v1/todos",
        json={"title": "Todo Reminder Link", "remind_at": "2024-01-01T00:00:00Z"},
    )
    assert r.status_code == 201, r.text
    todo_id = r.json()["id"]

    from app.config import clear_settings_cache, get_settings
    from app.services.reminder_service import run_once

    clear_settings_cache()
    created, delivered = run_once(get_settings(), force_no_lock=True)
    assert created >= 1 and delivered >= 1

    r = client.get("/api/v1/notifications")
    assert r.status_code == 200
    item = next(n for n in r.json()["items"] if "Todo Reminder Link" in n["title"])
    assert item["link"] == f"/todos?highlight={todo_id}"
    assert f"https://testserver/todos?highlight={todo_id}" in item["body"]
