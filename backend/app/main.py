from __future__ import annotations

import logging
import re
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .api import auth, catalog, dashboard, export, health, notifications, reminders, search, settings as settings_api, todos_tags, vault, wardrobe
from .config import Settings, get_settings
from .db import get_session_factory
from .deps import CSRF_COOKIE, SESSION_COOKIE, load_session_context, origin_allowed, unauthenticated
from .errors import APIError
from .logging_config import configure_logging
from .security.tokens import constant_time_equal, token_hmac
from .services.reminder_service import scheduler

logger = logging.getLogger("pms.http")

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
PUBLIC_PATHS = {
    "/api/v1/health",
    "/api/v1/auth/login",
    "/api/v1/auth/totp/verify",
}
PUBLIC_PREFIXES = ("/api/v1/auth/register",)
NO_STORE_PREFIXES = ("/api/v1/auth", "/api/v1/vault", "/api/v1/export", "/api/v1/settings")
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")

HTTP_ERROR_CODES = {
    400: ("BAD_REQUEST", "请求不合法"),
    401: ("UNAUTHENTICATED", "未登录或登录已失效"),
    403: ("FORBIDDEN", "禁止访问"),
    404: ("NOT_FOUND", "资源不存在"),
    405: ("METHOD_NOT_ALLOWED", "方法不允许"),
    409: ("CONFLICT", "资源冲突"),
    413: ("PAYLOAD_TOO_LARGE", "请求体过大"),
    415: ("UNSUPPORTED_MEDIA_TYPE", "仅支持 application/json"),
    422: ("VALIDATION_ERROR", "请求参数不合法"),
    429: ("RATE_LIMITED", "请求过于频繁"),
    503: ("SERVICE_UNAVAILABLE", "服务暂不可用"),
}


def build_error_payload(request: Request, code: str, message: str, details=None) -> dict:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details,
            "request_id": getattr(request.state, "request_id", ""),
        }
    }


def _error_response(request: Request, exc: APIError) -> JSONResponse:
    request.state.error_code = exc.code
    headers = dict(exc.headers or {})
    headers["X-Request-ID"] = getattr(request.state, "request_id", "")
    path = request.url.path
    if any(path.startswith(p) for p in NO_STORE_PREFIXES):
        headers["Cache-Control"] = "no-store"
    return JSONResponse(
        status_code=exc.status_code,
        content=build_error_payload(request, exc.code, exc.message, exc.details),
        headers=headers,
    )


async def access_middleware(request: Request, call_next):
    settings = get_settings()
    supplied = request.headers.get("X-Request-ID")
    if supplied and REQUEST_ID_RE.match(supplied):
        request_id = supplied
    else:
        request_id = "req_" + secrets.token_hex(12)
    request.state.request_id = request_id
    request.state.error_code = None
    start = time.perf_counter()
    path = request.url.path
    method = request.method
    is_api = path.startswith("/api/v1/")
    is_public = path in PUBLIC_PATHS or any(path.startswith(p) for p in PUBLIC_PREFIXES)
    is_login_or_totp = path in {"/api/v1/auth/login", "/api/v1/auth/totp/verify"}
    protected = is_api and not is_public

    response = None
    shared_db = None
    try:
        if protected:
            if method not in SAFE_METHODS and not is_login_or_totp:
                if not origin_allowed(request):
                    raise APIError(403, "CSRF_INVALID", "请求来源校验失败")
            if method not in SAFE_METHODS:
                content_type = request.headers.get("content-type", "")
                content_length = request.headers.get("content-length")
                has_body = bool(content_length and content_length != "0") or request.headers.get(
                    "transfer-encoding"
                ) == "chunked"
                if has_body and not content_type.lower().startswith("application/json"):
                    raise APIError(415, "UNSUPPORTED_MEDIA_TYPE", "仅支持 application/json 请求")
            shared_db = get_session_factory()()
            request.state.db = shared_db
            ctx = load_session_context(shared_db, request.cookies.get(SESSION_COOKIE))
            if ctx is None:
                raise unauthenticated()
            if method not in SAFE_METHODS:
                provided = request.headers.get("X-CSRF-Token") or ""
                if not provided or not constant_time_equal(
                    token_hmac(settings.app_secret_key, provided), ctx.session.csrf_hash
                ):
                    raise APIError(403, "CSRF_INVALID", "CSRF 校验失败")
            request.state.auth = ctx
        else:
            if is_api and method not in SAFE_METHODS:
                content_type = request.headers.get("content-type", "")
                content_length = request.headers.get("content-length")
                has_body = bool(content_length and content_length != "0") or request.headers.get(
                    "transfer-encoding"
                ) == "chunked"
                if has_body and not content_type.lower().startswith("application/json"):
                    raise APIError(415, "UNSUPPORTED_MEDIA_TYPE", "仅支持 application/json 请求")
        response = await call_next(request)
    except APIError as exc:
        response = _error_response(request, exc)
    finally:
        if shared_db is not None:
            try:
                shared_db.close()
            except Exception:
                pass
            request.state.db = None
    if response is None:
        raise RuntimeError("response missing")
    response.headers["X-Request-ID"] = request_id
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if any(path.startswith(p) for p in NO_STORE_PREFIXES):
        response.headers.setdefault("Cache-Control", "no-store")
    duration_ms = round((time.perf_counter() - start) * 1000, 2)
    user_id = None
    auth_ctx = getattr(request.state, "auth", None)
    if auth_ctx is not None:
        user_id = str(auth_ctx.user.id)
    logger.info(
        "request",
        extra={
            "extra_fields": {
                "request_id": request_id,
                "method": method,
                "path": path,
                "status": response.status_code,
                "duration_ms": duration_ms,
                "user_id": user_id,
                "error_code": request.state.error_code,
            }
        },
    )
    return response


def create_app(start_scheduler: bool | None = None) -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    # Fail closed on missing/placeholder runtime secrets.
    settings.validate_runtime_secrets()
    if start_scheduler is None:
        start_scheduler = settings.scheduler_enabled

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if start_scheduler:
            scheduler.start()
        try:
            yield
        finally:
            if start_scheduler:
                scheduler.stop()

    docs_url = "/docs" if settings.enable_docs else None
    redoc_url = "/redoc" if settings.enable_docs else None
    openapi_url = "/openapi.json" if settings.enable_docs else None
    application = FastAPI(
        title="Personal Management System",
        version=settings.app_version,
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=lifespan,
    )
    application.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_host_list)

    @application.middleware("http")
    async def _access(request: Request, call_next):
        return await access_middleware(request, call_next)

    @application.exception_handler(APIError)
    async def _api_error(request: Request, exc: APIError):
        return _error_response(request, exc)

    @application.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):
        details = []
        for err in exc.errors():
            loc = [str(part) for part in err.get("loc", []) if part not in ("body", "query", "path")]
            msg = str(err.get("msg", "参数不合法"))
            # Never echo submitted input values; only field path and sanitized message.
            details.append({"field": ".".join(loc) or "body", "message": msg[:200]})
        request.state.error_code = "VALIDATION_ERROR"
        return JSONResponse(
            status_code=422,
            content=build_error_payload(request, "VALIDATION_ERROR", "请求参数不合法", details),
            headers={"X-Request-ID": getattr(request.state, "request_id", "")},
        )

    @application.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        code, message = HTTP_ERROR_CODES.get(exc.status_code, ("HTTP_ERROR", "请求失败"))
        request.state.error_code = code
        headers = {"X-Request-ID": getattr(request.state, "request_id", "")}
        if getattr(exc, "headers", None):
            headers.update({k: v for k, v in exc.headers.items() if k.lower() != "content-length"})
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_payload(request, code, message),
            headers=headers,
        )

    @application.exception_handler(Exception)
    async def _unexpected_error(request: Request, exc: Exception):
        logger.error("unhandled error: %s", type(exc).__name__)
        request.state.error_code = "INTERNAL_ERROR"
        return JSONResponse(
            status_code=500,
            content=build_error_payload(request, "INTERNAL_ERROR", "服务器内部错误"),
            headers={"X-Request-ID": getattr(request.state, "request_id", "")},
        )

    application.include_router(health.router, prefix="/api/v1")
    application.include_router(auth.router, prefix="/api/v1")
    application.include_router(dashboard.router, prefix="/api/v1")
    application.include_router(wardrobe.router, prefix="/api/v1")
    application.include_router(catalog.router, prefix="/api/v1")
    application.include_router(vault.router, prefix="/api/v1")
    application.include_router(todos_tags.router, prefix="/api/v1")
    application.include_router(search.router, prefix="/api/v1")
    application.include_router(notifications.router, prefix="/api/v1")
    application.include_router(reminders.router, prefix="/api/v1")
    application.include_router(settings_api.router, prefix="/api/v1")
    application.include_router(export.router, prefix="/api/v1")
    return application


app = create_app() if __name__ != "__main__" else create_app()
