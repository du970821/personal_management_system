from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import smtplib
import ssl
import time
from email.message import EmailMessage
from typing import Any

import httpx

from ..config import Settings


class DeliveryError(Exception):
    def __init__(self, message: str, provider_code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.provider_code = provider_code


def sanitize_error(message: str, settings: Settings | None = None, limit: int = 500) -> str:
    text = str(message or "delivery failed")
    # Remove URL query strings and credentials.
    text = re.sub(r"https?://[^\s]+", "[url]", text)
    text = re.sub(r"(?i)(password|passwd|secret|token|authorization)\s*[=:]\s*\S+", r"\1=[redacted]", text)
    if settings is not None:
        for secret in (
            settings.smtp_password,
            settings.feishu_webhook_secret,
            settings.webhook_secret,
            settings.app_secret_key,
            settings.vault_master_key,
        ):
            if secret and len(secret) >= 4:
                text = text.replace(secret, "[redacted]")
    text = " ".join(text.split())
    return text[:limit]


def smtp_configured(settings: Settings) -> bool:
    return bool(settings.smtp_host and settings.smtp_from)


def feishu_configured(settings: Settings) -> bool:
    return bool(settings.feishu_webhook_url)


def webhook_configured(settings: Settings) -> bool:
    return bool(settings.webhook_url)


def send_email(settings: Settings, to_addr: str, title: str, body: str, link: str | None) -> str | None:
    if not smtp_configured(settings):
        raise DeliveryError("邮件渠道未配置", "not_configured")
    if not to_addr:
        raise DeliveryError("通知邮箱未配置", "missing_recipient")
    content = f"{title}\n\n{body}"
    if link:
        content += f"\n\n{link}"
    msg = EmailMessage()
    msg["Subject"] = title
    msg["From"] = settings.smtp_from
    msg["To"] = to_addr
    msg.set_content(content, charset="utf-8")
    timeout = settings.smtp_timeout_seconds
    mode = settings.smtp_tls_mode_effective
    try:
        if mode == "ssl":
            context = ssl.create_default_context()
            if not settings.smtp_verify_certs:
                context.check_hostname = False
                context.verify_mode = ssl.CERT_NONE
            server: smtplib.SMTP = smtplib.SMTP_SSL(
                settings.smtp_host, settings.smtp_port, timeout=timeout, context=context
            )
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=timeout)
            server.ehlo()
            if mode == "starttls":
                context = ssl.create_default_context()
                if not settings.smtp_verify_certs:
                    context.check_hostname = False
                    context.verify_mode = ssl.CERT_NONE
                server.starttls(context=context)
                server.ehlo()
        try:
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
        finally:
            try:
                server.quit()
            except Exception:
                try:
                    server.close()
                except Exception:
                    pass
        return None
    except smtplib.SMTPResponseException as exc:
        raise DeliveryError(sanitize_error(f"smtp error {exc.smtp_code}", settings), str(exc.smtp_code)) from exc
    except Exception as exc:
        raise DeliveryError(sanitize_error(f"smtp error: {type(exc).__name__}", settings), type(exc).__name__) from exc


def _feishu_sign(secret: str, timestamp: str) -> str:
    string_to_sign = f"{timestamp}\n{secret}"
    digest = hmac.new(string_to_sign.encode("utf-8"), digestmod=hashlib.sha256).digest()
    return base64.b64encode(digest).decode("ascii")


def send_feishu(settings: Settings, title: str, body: str, link: str | None) -> str | None:
    if not feishu_configured(settings):
        raise DeliveryError("飞书渠道未配置", "not_configured")
    text = f"{title}\n{body}"
    if link:
        text += f"\n{link}"
    payload: dict[str, Any] = {"msg_type": "text", "content": {"text": text}}
    if settings.feishu_webhook_secret:
        ts = str(int(time.time()))
        payload["timestamp"] = ts
        payload["sign"] = _feishu_sign(settings.feishu_webhook_secret, ts)
    try:
        with httpx.Client(timeout=settings.feishu_timeout_seconds, follow_redirects=False) as client:
            resp = client.post(
                settings.feishu_webhook_url,
                json=payload,
                headers={"Content-Type": "application/json"},
            )
    except Exception as exc:
        raise DeliveryError(sanitize_error(f"feishu request failed: {type(exc).__name__}", settings), type(exc).__name__) from exc
    if resp.status_code < 200 or resp.status_code >= 300:
        raise DeliveryError(
            sanitize_error(f"feishu http {resp.status_code}", settings), str(resp.status_code)
        )
    provider_code = "0"
    try:
        data = resp.json()
    except Exception:
        data = {}
    if isinstance(data, dict):
        code = data.get("code", data.get("StatusCode"))
        if code is not None:
            provider_code = str(code)
            if str(code) != "0":
                msg = data.get("msg") or data.get("StatusMessage") or "feishu rejected"
                raise DeliveryError(sanitize_error(f"feishu business error {code}", settings), str(code))
    return provider_code


def webhook_payload(
    *,
    event: str,
    title: str,
    body: str,
    link: str | None,
    scheduled_at: str | None = None,
    source_type: str | None = None,
    source_id: str | None = None,
) -> bytes:
    data = {
        "event": event,
        "title": title,
        "body": body,
        "link": link,
        "scheduled_at": scheduled_at,
        "source_type": source_type,
        "source_id": source_id,
        "channel": "webhook",
    }
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def send_webhook(settings: Settings, raw_body: bytes) -> str | None:
    if not webhook_configured(settings):
        raise DeliveryError("Webhook 渠道未配置", "not_configured")
    headers = {"Content-Type": "application/json"}
    if settings.webhook_secret:
        ts = str(int(time.time()))
        signature = hmac.new(
            settings.webhook_secret.encode("utf-8"), ts.encode("utf-8") + b"." + raw_body, hashlib.sha256
        ).hexdigest()
        headers["X-PMS-Timestamp"] = ts
        headers["X-PMS-Signature"] = f"sha256={signature}"
    try:
        with httpx.Client(timeout=settings.webhook_timeout_seconds, follow_redirects=False) as client:
            resp = client.post(settings.webhook_url, content=raw_body, headers=headers)
    except Exception as exc:
        raise DeliveryError(sanitize_error(f"webhook request failed: {type(exc).__name__}", settings), type(exc).__name__) from exc
    if resp.status_code < 200 or resp.status_code >= 300:
        raise DeliveryError(sanitize_error(f"webhook http {resp.status_code}", settings), str(resp.status_code))
    return str(resp.status_code)


def send_test_message(settings: Settings, channel: str, to_email: str | None) -> tuple[bool, str | None]:
    title = "PMS 测试提醒"
    body = "这是一条来自个人管理系统的测试消息，用于确认提醒渠道配置正确。"
    link = settings.effective_public_url
    if channel == "email":
        code = send_email(settings, to_email or "", title, body, link)
        return True, code
    if channel == "feishu":
        code = send_feishu(settings, title, body, link)
        return True, code
    if channel == "webhook":
        raw = webhook_payload(event="pms.test", title=title, body=body, link=link)
        code = send_webhook(settings, raw)
        return True, code
    raise DeliveryError("不支持的渠道", "unsupported_channel")
