from __future__ import annotations

from typing import Any


class APIError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers or {}


def not_found(message: str = "资源不存在") -> APIError:
    return APIError(404, "NOT_FOUND", message)


def conflict(message: str = "资源冲突", details: Any = None) -> APIError:
    return APIError(409, "CONFLICT", message, details=details)


def validation_error(message: str = "请求参数不合法", details: Any = None) -> APIError:
    return APIError(422, "VALIDATION_ERROR", message, details=details)


def bad_request(message: str = "请求不合法") -> APIError:
    return APIError(400, "BAD_REQUEST", message)


class VaultDecryptFailed(Exception):
    pass


class VaultKeyUnavailable(Exception):
    pass
