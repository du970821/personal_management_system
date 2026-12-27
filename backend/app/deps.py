from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import get_settings
from .errors import APIError
from .models import AuditEvent, Session as SessionModel, User
from .security.tokens import token_hmac

SESSION_COOKIE = "pms_session"
CSRF_COOKIE = "pms_csrf"
MFA_COOKIE = "pms_mfa"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


@dataclass
class AuthContext:
    session: SessionModel
    user: User


def unauthenticated() -> APIError:
    return APIError(401, "UNAUTHENTICATED", "未登录或登录已失效")


def load_session_context(db: Session, token: str | None) -> AuthContext | None:
    if not token:
        return None
    settings = get_settings()
    token_hash = token_hmac(settings.app_secret_key, token)
    sess = db.scalars(select(SessionModel).where(SessionModel.token_hash == token_hash)).first()
    if sess is None or sess.revoked_at is not None:
        return None
    now = utcnow()
    expires_at = ensure_aware(sess.expires_at)
    last_seen = ensure_aware(sess.last_seen_at)
    idle_deadline = last_seen + timedelta(minutes=settings.session_idle_minutes)
    if expires_at <= now or idle_deadline <= now:
        return None
    user = db.get(User, sess.user_id)
    if user is None:
        return None
    if (now - last_seen).total_seconds() >= 60:
        sess.last_seen_at = now
        db.commit()
    return AuthContext(session=sess, user=user)


def get_ctx(request: Request) -> AuthContext:
    ctx = getattr(request.state, "auth", None)
    if ctx is None:
        raise unauthenticated()
    return ctx


def require_step_up(ctx: AuthContext) -> None:
    until = ctx.session.step_up_until
    if until is None or ensure_aware(until) <= utcnow():
        raise APIError(403, "STEP_UP_REQUIRED", "敏感操作需要重新验证")


def origin_allowed(request: Request) -> bool:
    origin = request.headers.get("origin")
    referer = request.headers.get("referer")
    candidate = origin or referer
    if not candidate:
        return True
    try:
        parsed = urlparse(candidate)
        got = f"{parsed.scheme}://{parsed.netloc}"
    except Exception:
        return False
    expected = urlparse(get_settings().effective_public_url)
    exp = f"{expected.scheme}://{expected.netloc}"
    return got == exp


def client_ip(request: Request) -> str:
    return request.client.host if request.client and request.client.host else "unknown"


def rate_limit_count(db: Session, *, action: str, user_id, since: datetime, extra: dict | None = None) -> int:
    stmt = select(func.count(AuditEvent.id)).where(
        AuditEvent.action == action,
        AuditEvent.user_id == user_id,
        AuditEvent.created_at >= since,
    )
    count = db.scalar(stmt) or 0
    if not extra:
        return int(count)
    # For small windows we filter metadata in Python to keep SQL portable.
    rows = db.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.action == action,
            AuditEvent.user_id == user_id,
            AuditEvent.created_at >= since,
        )
        .order_by(AuditEvent.id.desc())
    ).all()
    matched = 0
    for row in rows:
        meta = row.extra_metadata or {}
        if all(meta.get(k) == v for k, v in extra.items()):
            matched += 1
    return matched


def enforce_rate_limit(
    db: Session,
    *,
    action: str,
    user_id,
    limit: int,
    window_seconds: int,
    extra: dict | None = None,
    message: str = "操作过于频繁，请稍后再试",
) -> None:
    now = utcnow()
    since = now - timedelta(seconds=window_seconds)
    count = rate_limit_count(db, action=action, user_id=user_id, since=since, extra=extra)
    if count >= limit:
        rows = db.scalars(
            select(AuditEvent.created_at)
            .where(
                AuditEvent.action == action,
                AuditEvent.user_id == user_id,
                AuditEvent.created_at >= since,
            )
            .order_by(AuditEvent.created_at.asc())
        ).all()
        retry_after = window_seconds
        if rows:
            oldest = ensure_aware(rows[0])
            retry_after = max(1, int((oldest + timedelta(seconds=window_seconds) - now).total_seconds()))
        raise APIError(
            429,
            "RATE_LIMITED",
            message,
            headers={"Retry-After": str(retry_after)},
        )


def seconds_since(dt: datetime) -> float:
    return (datetime.now(timezone.utc) - dt).total_seconds()


def monotonic() -> float:
    return time.monotonic()
