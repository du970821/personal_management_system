from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import (
    CSRF_COOKIE,
    MFA_COOKIE,
    SESSION_COOKIE,
    AuthContext,
    client_ip,
    enforce_rate_limit,
    ensure_aware,
    get_ctx,
)
from ..errors import APIError, VaultDecryptFailed, VaultKeyUnavailable
from ..models import (
    AuditEvent,
    LoginAttempt,
    MfaChallenge,
    RegistrationAttempt,
    Session as SessionModel,
    User,
    UserSettings,
)
from ..schemas import (
    ChangePasswordRequest,
    LoginRequest,
    RegisterRequest,
    StepUpRequest,
    TotpVerifyRequest,
)
from ..security.crypto import VaultCrypto
from ..security.passwords import hash_password, verify_dummy, verify_password
from ..security.tokens import constant_time_equal, new_token, token_hmac
from ..security.totp import verify_code
from ..serializers import audit, iso, user_agent

router = APIRouter(prefix="/auth", tags=["auth"])


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _rate_limit_response(oldest: datetime | None, window_seconds: int) -> APIError:
    now = utcnow()
    retry = window_seconds
    if oldest is not None:
        retry = max(1, int((oldest + timedelta(seconds=window_seconds) - now).total_seconds()))
    return APIError(
        429,
        "RATE_LIMITED",
        "尝试过于频繁，请稍后再试",
        headers={"Retry-After": str(retry)},
    )


def _check_login_rate_limit(db: Session, email_lower: str, ip: str) -> None:
    settings = get_settings()
    window = settings.auth_fail_window_minutes * 60
    since = utcnow() - timedelta(seconds=window)
    base = select(LoginAttempt).where(
        LoginAttempt.created_at >= since, LoginAttempt.success.is_(False)
    )
    account_rows = db.scalars(
        base.where(LoginAttempt.email_lower == email_lower, LoginAttempt.ip == ip).order_by(
            LoginAttempt.created_at.asc()
        )
    ).all()
    if len(account_rows) >= settings.auth_max_failures_per_account:
        raise _rate_limit_response(account_rows[0].created_at, window)
    ip_rows = db.scalars(base.where(LoginAttempt.ip == ip).order_by(LoginAttempt.created_at.asc())).all()
    if len(ip_rows) >= settings.auth_max_failures_per_ip:
        raise _rate_limit_response(ip_rows[0].created_at, window)


def _retry_seconds(oldest: datetime, window_seconds: int) -> int:
    now = utcnow()
    return max(1, int((ensure_aware(oldest) + timedelta(seconds=window_seconds) - now).total_seconds()))


def _check_registration_rate_limit(db: Session, email_lower: str, ip: str) -> None:
    settings = get_settings()
    window = max(1, settings.register_window_minutes) * 60
    since = utcnow() - timedelta(seconds=window)
    email_rows = db.scalars(
        select(RegistrationAttempt.created_at)
        .where(
            RegistrationAttempt.email_lower == email_lower,
            RegistrationAttempt.ip == ip,
            RegistrationAttempt.created_at >= since,
        )
        .order_by(RegistrationAttempt.created_at.asc())
    ).all()
    ip_rows = db.scalars(
        select(RegistrationAttempt.created_at)
        .where(RegistrationAttempt.ip == ip, RegistrationAttempt.created_at >= since)
        .order_by(RegistrationAttempt.created_at.asc())
    ).all()
    retry_values: list[int] = []
    if len(email_rows) >= settings.register_max_attempts_per_email:
        retry_values.append(_retry_seconds(email_rows[0], window))
    if len(ip_rows) >= settings.register_max_attempts_per_ip:
        retry_values.append(_retry_seconds(ip_rows[0], window))
    if retry_values:
        raise APIError(
            429,
            "RATE_LIMITED",
            "尝试过于频繁，请稍后再试",
            headers={"Retry-After": str(max(retry_values))},
        )


def _user_public(db: Session, user: User) -> dict:
    us = db.get(UserSettings, user.id)
    return {
        "id": str(user.id),
        "email": user.email,
        "timezone": us.timezone if us else "Asia/Shanghai",
        "totp_enabled": bool(user.totp_enabled),
        "created_at": iso(user.created_at),
    }


def _auth_session_payload(db: Session, user: User, session: SessionModel, csrf_token: str) -> dict:
    now = utcnow()
    settings = get_settings()
    expires_at = ensure_aware(session.expires_at)
    idle_seconds = max(0, int((now + timedelta(minutes=settings.session_idle_minutes) - now).total_seconds()))
    return {
        "user": _user_public(db, user),
        "csrf_token": csrf_token,
        "session": {
            "expires_at": iso(expires_at),
            "idle_expires_in_seconds": idle_seconds,
            "step_up_until": iso(session.step_up_until),
        },
    }


def _set_auth_cookies(response: Response, session_token: str, csrf_token: str, max_age: int) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        session_token,
        max_age=max_age,
        path="/",
        secure=get_settings().cookie_secure,
        httponly=True,
        samesite="lax",
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf_token,
        max_age=max_age,
        path="/",
        secure=get_settings().cookie_secure,
        httponly=False,
        samesite="lax",
    )


def _clear_mfa_cookie(response: Response) -> None:
    response.set_cookie(
        MFA_COOKIE,
        "",
        max_age=0,
        path="/api/v1/auth",
        secure=get_settings().cookie_secure,
        httponly=True,
        samesite="strict",
    )


def _issue_session(db: Session, request: Request, user: User) -> tuple[SessionModel, str, str, timedelta]:
    settings = get_settings()
    now = utcnow()
    session_token = new_token(32)
    csrf_token = new_token(32)
    absolute = timedelta(hours=settings.session_absolute_hours)
    session = SessionModel(
        user_id=user.id,
        token_hash=token_hmac(settings.app_secret_key, session_token),
        csrf_hash=token_hmac(settings.app_secret_key, csrf_token),
        expires_at=now + absolute,
        last_seen_at=now,
        ip=client_ip(request),
        user_agent=user_agent(request),
    )
    db.add(session)
    db.flush()
    audit(db, "login_success", user_id=user.id, session_id=session.id, request=request)
    return session, session_token, csrf_token, absolute


@router.post("/register", status_code=201)
def register(payload: RegisterRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    email_lower = payload.email
    ip = client_ip(request)
    _check_registration_rate_limit(db, email_lower, ip)
    existing = db.scalars(select(User).where(func.lower(User.email) == email_lower)).first()
    if existing is not None:
        db.add(RegistrationAttempt(email_lower=email_lower, ip=ip, success=False))
        audit(
            db,
            "register_failed",
            user_id=None,
            request=request,
            metadata={"reason": "email_exists", "email_domain": email_lower.split("@")[-1]},
        )
        db.commit()
        raise APIError(409, "EMAIL_ALREADY_REGISTERED", "该邮箱已注册")
    user = User(email=email_lower, password_hash=hash_password(payload.password), totp_enabled=False)
    db.add(user)
    try:
        db.flush()
        db.add(
            UserSettings(
                user_id=user.id,
                timezone="Asia/Shanghai",
                notification_email=email_lower,
                email_enabled=False,
                feishu_enabled=False,
                webhook_enabled=False,
                default_remind_days=[7, 1, 0],
            )
        )
        db.add(RegistrationAttempt(email_lower=email_lower, ip=ip, success=True))
        audit(
            db,
            "register",
            user_id=user.id,
            request=request,
            metadata={"email_domain": email_lower.split("@")[-1]},
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        db.add(RegistrationAttempt(email_lower=email_lower, ip=ip, success=False))
        audit(
            db,
            "register_failed",
            user_id=None,
            request=request,
            metadata={"reason": "email_exists", "email_domain": email_lower.split("@")[-1]},
        )
        db.commit()
        raise APIError(409, "EMAIL_ALREADY_REGISTERED", "该邮箱已注册")
    return {"user": _user_public(db, user)}


@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    settings = get_settings()
    response.headers["Cache-Control"] = "no-store"
    email_lower = str(payload.email).strip().lower()
    ip = client_ip(request)
    _check_login_rate_limit(db, email_lower, ip)
    user = db.scalars(select(User).where(func.lower(User.email) == email_lower)).first()
    ok = verify_password(user.password_hash if user else None, payload.password)
    if not ok:
        if user is None:
            verify_dummy(payload.password)
        db.add(LoginAttempt(email_lower=email_lower, ip=ip, success=False))
        audit(
            db,
            "login_failed",
            user_id=user.id if user else None,
            request=request,
            metadata={"reason": "invalid_credentials"},
        )
        db.commit()
        raise APIError(401, "INVALID_CREDENTIALS", "邮箱或密码不正确")
    if user is None:
        raise APIError(401, "INVALID_CREDENTIALS", "邮箱或密码不正确")
    if not user.totp_enabled:
        db.add(LoginAttempt(email_lower=email_lower, ip=ip, success=True))
        session, session_token, csrf_token, absolute = _issue_session(db, request, user)
        db.commit()
        _set_auth_cookies(response, session_token, csrf_token, int(absolute.total_seconds()))
        _clear_mfa_cookie(response)
        return {"mfa_required": False, **_auth_session_payload(db, user, session, csrf_token)}
    if not user.totp_ciphertext or not user.totp_nonce or user.totp_key_version is None:
        db.add(LoginAttempt(email_lower=email_lower, ip=ip, success=True))
        db.commit()
        raise APIError(403, "MFA_NOT_ENROLLED", "尚未绑定动态码，请联系运维重置")
    db.add(LoginAttempt(email_lower=email_lower, ip=ip, success=True))
    challenge_token = new_token(32)
    challenge = MfaChallenge(
        user_id=user.id,
        token_hash=token_hmac(settings.app_secret_key, challenge_token),
        expires_at=utcnow() + timedelta(seconds=settings.mfa_challenge_ttl_seconds),
        attempts=0,
        max_attempts=5,
        ip=ip,
        user_agent=user_agent(request),
    )
    db.add(challenge)
    db.commit()
    response.set_cookie(
        MFA_COOKIE,
        challenge_token,
        max_age=settings.mfa_challenge_ttl_seconds,
        path="/api/v1/auth",
        secure=get_settings().cookie_secure,
        httponly=True,
        samesite="strict",
    )
    return {"mfa_required": True, "expires_in": settings.mfa_challenge_ttl_seconds}


def _totp_failure_limited(db: Session, user_id, window_seconds: int, limit: int) -> None:
    since = utcnow() - timedelta(seconds=window_seconds)
    rows = db.scalars(
        select(AuditEvent.created_at)
        .where(
            AuditEvent.action == "totp_failed",
            AuditEvent.user_id == user_id,
            AuditEvent.created_at >= since,
        )
        .order_by(AuditEvent.created_at.asc())
    ).all()
    if len(rows) >= limit:
        raise _rate_limit_response(ensure_aware(rows[0]), window_seconds)


@router.post("/totp/verify")
def totp_verify(payload: TotpVerifyRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    settings = get_settings()
    response.headers["Cache-Control"] = "no-store"
    token = request.cookies.get(MFA_COOKIE)
    if not token:
        raise APIError(401, "MFA_CHALLENGE_INVALID", "验证已过期，请重新登录")
    challenge = db.scalars(
        select(MfaChallenge).where(
            MfaChallenge.token_hash == token_hmac(settings.app_secret_key, token)
        )
    ).first()
    now = utcnow()
    if (
        challenge is None
        or challenge.consumed_at is not None
        or ensure_aware(challenge.expires_at) <= now
        or challenge.attempts >= challenge.max_attempts
    ):
        _clear_mfa_cookie(response)
        raise APIError(401, "MFA_CHALLENGE_INVALID", "验证已过期，请重新登录")
    _totp_failure_limited(db, challenge.user_id, 300, 10)
    user = db.get(User, challenge.user_id)
    if user is None or not user.totp_ciphertext or not user.totp_nonce or user.totp_key_version is None:
        _clear_mfa_cookie(response)
        raise APIError(401, "MFA_CHALLENGE_INVALID", "验证已过期，请重新登录")
    crypto = VaultCrypto.from_settings(settings)
    try:
        secret = crypto.decrypt_totp(
            user_id=str(user.id),
            ciphertext=user.totp_ciphertext,
            nonce=user.totp_nonce,
            key_version=user.totp_key_version,
        )
    except VaultKeyUnavailable:
        raise APIError(503, "VAULT_KEY_UNAVAILABLE", "主密钥不可用，请检查配置")
    except VaultDecryptFailed:
        raise APIError(500, "VAULT_DECRYPT_FAILED", "动态码校验失败")
    matched_step = verify_code(
        secret, payload.code, last_used_step=user.totp_last_used_step, check_replay=True
    )
    if matched_step is None:
        challenge.attempts += 1
        audit(db, "totp_failed", user_id=user.id, request=request, metadata={})
        db.commit()
        raise APIError(401, "TOTP_INVALID", "动态码不正确或已使用")
    challenge.consumed_at = now
    user.totp_last_used_step = matched_step
    user.updated_at = now
    session, session_token, csrf_token, absolute = _issue_session(db, request, user)
    db.commit()
    _set_auth_cookies(response, session_token, csrf_token, int(absolute.total_seconds()))
    _clear_mfa_cookie(response)
    return _auth_session_payload(db, user, session, csrf_token)


@router.get("/me")
def me(request: Request, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    ctx: AuthContext = get_ctx(request)
    csrf_cookie = request.cookies.get(CSRF_COOKIE)
    csrf_token = csrf_cookie or ""
    expected_hash = token_hmac(get_settings().app_secret_key, csrf_token) if csrf_token else ""
    if not csrf_token or not constant_time_equal(expected_hash, ctx.session.csrf_hash):
        csrf_token = new_token(32)
        ctx.session.csrf_hash = token_hmac(get_settings().app_secret_key, csrf_token)
        db.commit()
        response.set_cookie(
            CSRF_COOKIE,
            csrf_token,
            max_age=get_settings().session_absolute_hours * 3600,
            path="/",
            secure=get_settings().cookie_secure,
            httponly=False,
            samesite="lax",
        )
    return _auth_session_payload(db, ctx.user, ctx.session, csrf_token)


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    settings = get_settings()
    response.headers["Cache-Control"] = "no-store"
    ctx: AuthContext = get_ctx(request)
    enforce_rate_limit(
        db,
        action="change_password_failed",
        user_id=ctx.user.id,
        limit=settings.change_password_max_failures,
        window_seconds=max(1, settings.change_password_window_minutes) * 60,
        message="当前密码尝试过于频繁，请稍后再试",
    )
    if not verify_password(ctx.user.password_hash, payload.current_password):
        audit(
            db,
            "change_password_failed",
            user_id=ctx.user.id,
            session_id=ctx.session.id,
            request=request,
            metadata={"reason": "invalid_current_password"},
        )
        db.commit()
        raise APIError(400, "INVALID_CURRENT_PASSWORD", "当前密码不正确")
    if verify_password(ctx.user.password_hash, payload.new_password):
        raise APIError(400, "PASSWORD_UNCHANGED", "新密码不能与当前密码相同")
    now = utcnow()
    ctx.user.password_hash = hash_password(payload.new_password)
    ctx.user.updated_at = now
    revoked = db.execute(
        update(SessionModel)
        .where(
            SessionModel.user_id == ctx.user.id,
            SessionModel.id != ctx.session.id,
            SessionModel.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    ).rowcount
    ctx.session.step_up_until = None
    db.execute(
        update(MfaChallenge)
        .where(MfaChallenge.user_id == ctx.user.id, MfaChallenge.consumed_at.is_(None))
        .values(consumed_at=now)
    )
    audit(
        db,
        "password_changed",
        user_id=ctx.user.id,
        session_id=ctx.session.id,
        request=request,
        metadata={"revoked_sessions": int(revoked or 0)},
    )
    db.commit()
    return {"changed": True, "revoked_other_sessions": int(revoked or 0)}


@router.post("/step-up")
def step_up(payload: StepUpRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    settings = get_settings()
    response.headers["Cache-Control"] = "no-store"
    ctx: AuthContext = get_ctx(request)
    now = utcnow()
    since = now - timedelta(seconds=300)
    failures = db.scalars(
        select(AuditEvent.created_at)
        .where(
            AuditEvent.action == "step_up_failed",
            AuditEvent.user_id == ctx.user.id,
            AuditEvent.created_at >= since,
        )
        .order_by(AuditEvent.created_at.asc())
    ).all()
    if len(failures) >= 5:
        raise _rate_limit_response(ensure_aware(failures[0]), 300)
    password_ok = verify_password(ctx.user.password_hash, payload.password)
    code_ok = False
    if password_ok and not ctx.user.totp_enabled:
        code_ok = True
    elif (
        password_ok
        and payload.code is not None
        and ctx.user.totp_ciphertext
        and ctx.user.totp_nonce
        and ctx.user.totp_key_version
    ):
        try:
            secret = VaultCrypto.from_settings(settings).decrypt_totp(
                user_id=str(ctx.user.id),
                ciphertext=ctx.user.totp_ciphertext,
                nonce=ctx.user.totp_nonce,
                key_version=ctx.user.totp_key_version,
            )
            # Step-up re-authenticates within an existing session; it accepts the
            # current time-window code without consuming the login anti-replay step.
            code_ok = verify_code(secret, payload.code, check_replay=False) is not None
        except VaultKeyUnavailable:
            raise APIError(503, "VAULT_KEY_UNAVAILABLE", "主密钥不可用，请检查配置")
        except VaultDecryptFailed:
            code_ok = False
    if not (password_ok and code_ok):
        audit(
            db,
            "step_up_failed",
            user_id=ctx.user.id,
            session_id=ctx.session.id,
            request=request,
            metadata={},
        )
        db.commit()
        raise APIError(401, "STEP_UP_FAILED", "密码或动态码不正确")
    until = now + timedelta(seconds=settings.step_up_ttl_seconds)
    ctx.session.step_up_until = until
    audit(
        db,
        "step_up_success",
        user_id=ctx.user.id,
        session_id=ctx.session.id,
        request=request,
        metadata={},
    )
    db.commit()
    return {"step_up_until": iso(until)}


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    ctx: AuthContext = get_ctx(request)
    now = utcnow()
    ctx.session.revoked_at = now
    audit(db, "logout", user_id=ctx.user.id, session_id=ctx.session.id, request=request)
    db.commit()
    for name, path, httponly, samesite in (
        (SESSION_COOKIE, "/", True, "lax"),
        (CSRF_COOKIE, "/", False, "lax"),
        (MFA_COOKIE, "/api/v1/auth", True, "strict"),
    ):
        response.delete_cookie(name, path=path, secure=get_settings().cookie_secure, httponly=httponly, samesite=samesite)
    response.status_code = 204
    response.headers["Cache-Control"] = "no-store"
    return response
