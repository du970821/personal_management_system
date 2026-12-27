from __future__ import annotations

import base64
import binascii
import re
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PLACEHOLDER_RE = re.compile(r"(change-me|changeme|replace-me|placeholder|example-secret)", re.I)


class ConfigError(RuntimeError):
    pass


def _is_placeholder(value: str | None) -> bool:
    if not value:
        return True
    return bool(PLACEHOLDER_RE.search(value))


def decode_master_key(raw: str) -> bytes:
    """Accept 32-byte base64 or 64-char hex. Reject anything else (fail closed)."""
    if not raw or _is_placeholder(raw):
        raise ConfigError("VAULT_MASTER_KEY is missing or uses a placeholder")
    value = raw.strip()
    if re.fullmatch(r"[0-9a-fA-F]{64}", value):
        return bytes.fromhex(value)
    try:
        decoded = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ConfigError("VAULT_MASTER_KEY must be 32-byte base64 or 64-char hex") from exc
    if len(decoded) != 32:
        raise ConfigError("VAULT_MASTER_KEY must decode to exactly 32 bytes")
    return decoded


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore", case_sensitive=False)

    public_host: str = "127.0.0.1"
    public_port: int = 18080
    public_url: str = ""
    app_env: str = "production"
    app_version: str = "1.0.0"
    git_commit: str = "unknown"
    log_level: str = "INFO"
    trusted_hosts: str = ""
    enable_docs: bool = False
    tz: str = "UTC"

    database_url: str = "postgresql+psycopg://pms:pms@db:5432/pms"

    postgres_db: str = "pms"
    postgres_user: str = "pms"
    postgres_password: str = ""

    app_secret_key: str = ""
    vault_master_key: str = ""
    vault_master_key_version: int = 1
    vault_master_key_previous: str = ""
    vault_master_key_previous_version: int = 0

    admin_email: str = ""
    admin_password: str = ""

    session_idle_minutes: int = 120
    session_absolute_hours: int = 12
    mfa_challenge_ttl_seconds: int = 300
    step_up_ttl_seconds: int = 300
    auth_fail_window_minutes: int = 15
    auth_max_failures_per_account: int = 5
    auth_max_failures_per_ip: int = 20
    register_window_minutes: int = 15
    register_max_attempts_per_email: int = 5
    register_max_attempts_per_ip: int = 20
    change_password_window_minutes: int = 15
    change_password_max_failures: int = 5
    totp_issuer: str = "PMS"

    reminder_scan_interval_seconds: int = 60
    reminder_local_time: str = "09:00"
    reminder_max_attempts: int = 5
    reminder_backoff_seconds: str = "60,300,1800,7200,21600"
    reminder_batch_size: int = 50
    reminder_stale_sending_seconds: int = 600
    scheduler_enabled: bool = True

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_tls_mode: str = ""
    smtp_tls: str = ""
    smtp_verify_certs: bool = True
    smtp_timeout_seconds: int = 10

    feishu_webhook_url: str = ""
    feishu_webhook_secret: str = ""
    feishu_timeout_seconds: int = 10

    webhook_url: str = ""
    webhook_secret: str = ""
    webhook_timeout_seconds: int = 10

    backup_dir: str = "/opt/personal_management_system/backups"
    backup_retention_days: int = 14
    tls_mode: str = "selfsigned"
    tls_cert_path: str = ""
    tls_key_path: str = ""
    tls_hsts: bool = False

    @field_validator("vault_master_key_previous_version", mode="before")
    @classmethod
    def _empty_previous_version(cls, v):
        if v is None or (isinstance(v, str) and not v.strip()):
            return 0
        return v

    @field_validator("vault_master_key_version", mode="before")
    @classmethod
    def _empty_current_version(cls, v):
        if v is None or (isinstance(v, str) and not v.strip()):
            return 1
        return v

    @field_validator("vault_master_key_version", "vault_master_key_previous_version")
    @classmethod
    def _positive_or_zero(cls, v: int) -> int:
        if v < 0:
            raise ValueError("key version must be non-negative")
        return v

    @property
    def effective_public_url(self) -> str:
        if self.public_url:
            return self.public_url.rstrip("/")
        host = self.public_host
        return f"https://{host}:{self.public_port}"

    @property
    def cookie_secure(self) -> bool:
        """Cookies must be Secure only when the public URL is HTTPS.

        Browsers refuse to store Secure cookies on plain-HTTP origins, which
        would break login when the app is published over http://.
        """
        return self.effective_public_url.lower().startswith("https://")

    @property
    def trusted_host_list(self) -> list[str]:
        if self.trusted_hosts.strip():
            return [h.strip() for h in self.trusted_hosts.split(",") if h.strip()]
        hosts = [self.public_host, "127.0.0.1", "localhost"]
        return [h for h in hosts if h]

    @property
    def smtp_tls_mode_effective(self) -> str:
        mode = (self.smtp_tls_mode or "").strip().lower()
        if mode in {"starttls", "ssl", "none"}:
            return mode
        legacy = (self.smtp_tls or "").strip().lower()
        if legacy in {"false", "0", "no", "off"}:
            return "none"
        if legacy in {"true", "1", "yes", "on"}:
            return "ssl" if self.smtp_port == 465 else "starttls"
        return "starttls"

    @property
    def backoff_seconds(self) -> list[int]:
        out: list[int] = []
        for part in self.reminder_backoff_seconds.split(","):
            part = part.strip()
            if not part:
                continue
            try:
                out.append(max(0, int(part)))
            except ValueError:
                continue
        return out or [60, 300, 1800, 7200, 21600]

    def vault_keys(self) -> dict[int, bytes]:
        keys: dict[int, bytes] = {}
        if self.vault_master_key_previous:
            if self.vault_master_key_previous_version <= 0:
                raise ConfigError("VAULT_MASTER_KEY_PREVIOUS_VERSION must be a positive integer")
            if self.vault_master_key_previous_version >= self.vault_master_key_version:
                raise ConfigError("previous key version must be lower than current key version")
            keys[self.vault_master_key_previous_version] = decode_master_key(self.vault_master_key_previous)
        keys[self.vault_master_key_version] = decode_master_key(self.vault_master_key)
        return keys

    def validate_runtime_secrets(self) -> None:
        if self.vault_master_key_version <= 0:
            raise ConfigError("VAULT_MASTER_KEY_VERSION must be a positive integer")
        self.vault_keys()
        if _is_placeholder(self.app_secret_key) or len(self.app_secret_key.encode("utf-8")) < 32:
            raise ConfigError("APP_SECRET_KEY is missing, placeholder, or shorter than 32 bytes")

    def channel_configured(self, channel: str) -> bool:
        if channel == "email":
            return bool(self.smtp_host and self.smtp_from)
        if channel == "feishu":
            return bool(self.feishu_webhook_url)
        if channel == "webhook":
            return bool(self.webhook_url)
        if channel == "in_app":
            return True
        return False


@lru_cache
def get_settings() -> Settings:
    return Settings()


def clear_settings_cache() -> None:
    get_settings.cache_clear()
