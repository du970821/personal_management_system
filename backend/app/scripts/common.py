from __future__ import annotations

import os
from pathlib import Path

from ..config import Settings, get_settings
from ..errors import VaultDecryptFailed, VaultKeyUnavailable
from ..security.crypto import VaultCrypto
from ..security.tokens import new_token
from ..security.totp import generate_secret, provisioning_uri


class ScriptError(RuntimeError):
    pass


def secrets_dir() -> Path:
    raw = os.environ.get("SECRETS_DIR", "/app/secrets")
    path = Path(raw)
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass
    return path


def write_totp_files(email: str, secret: str, issuer: str) -> tuple[Path, Path]:
    import qrcode

    directory = secrets_dir()
    uri = provisioning_uri(secret, email, issuer)
    safe_email = email.replace("/", "_").replace("\\", "_")
    txt_path = directory / f"totp-{safe_email}.txt"
    qr_path = directory / "totp-qr.png"
    old_umask = os.umask(0o077)
    try:
        txt_path.write_text(uri, encoding="utf-8")
        os.chmod(txt_path, 0o600)
        img = qrcode.make(uri)
        img.save(qr_path)
        os.chmod(qr_path, 0o600)
    finally:
        os.umask(old_umask)
    return txt_path, qr_path


def get_crypto(settings: Settings | None = None) -> VaultCrypto:
    settings = settings or get_settings()
    settings.validate_runtime_secrets()
    return VaultCrypto.from_settings(settings)


def new_totp_secret() -> str:
    return generate_secret()


def new_reset_token() -> str:
    return new_token(16)
