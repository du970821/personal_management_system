from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from email.utils import parseaddr

from sqlalchemy import func, select, update

from ..config import ConfigError, get_settings
from ..db import get_session_factory
from ..models import MfaChallenge, Session as SessionModel, User, UserSettings
from ..schemas import validate_password_policy
from ..security.crypto import VaultCrypto
from ..security.passwords import hash_password
from ..security.totp import generate_secret
from ..serializers import audit
from .common import ScriptError, write_totp_files


def _validate_email(value: str) -> str:
    value = (value or "").strip().lower()
    name, addr = parseaddr(value)
    if not value or name or addr != value or "@" not in value or "." not in value.split("@")[-1]:
        raise ScriptError("ADMIN_EMAIL 格式不合法")
    return value


def _validate_password(password: str) -> str:
    try:
        return validate_password_policy(password)
    except ValueError as exc:
        raise ScriptError(f"ADMIN_PASSWORD 不合规：{exc}") from exc


def _revoke_sessions(db, user_id) -> int:
    result = db.execute(
        update(SessionModel)
        .where(SessionModel.user_id == user_id, SessionModel.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )
    return int(result.rowcount or 0)


def _consume_challenges(db, user_id) -> None:
    db.execute(
        update(MfaChallenge)
        .where(MfaChallenge.user_id == user_id, MfaChallenge.consumed_at.is_(None))
        .values(consumed_at=datetime.now(timezone.utc))
    )


def _set_totp(db, user: User, settings, crypto: VaultCrypto) -> tuple[str, str]:
    secret = generate_secret()
    ciphertext, nonce, key_version = crypto.encrypt_totp(user_id=str(user.id), secret_b32=secret)
    user.totp_ciphertext = ciphertext
    user.totp_nonce = nonce
    user.totp_key_version = key_version
    user.totp_enabled = True
    user.totp_last_used_step = None
    return secret, write_totp_files(user.email, secret, settings.totp_issuer)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Initialize or update the admin PMS user")
    parser.add_argument("--reset-totp", action="store_true")
    parser.add_argument("--reset-password", action="store_true")
    args = parser.parse_args(argv)
    try:
        settings = get_settings()
        settings.validate_runtime_secrets()
        email = _validate_email(settings.admin_email)
        crypto = VaultCrypto.from_settings(settings)
        session_factory = get_session_factory()
        with session_factory() as db:
            user = db.scalars(select(User).where(func.lower(User.email) == email)).first()
            if user is None:
                password = _validate_password(settings.admin_password)
                user = User(email=email, password_hash=hash_password(password), totp_enabled=False)
                db.add(user)
                db.flush()
                if db.get(UserSettings, user.id) is None:
                    db.add(
                        UserSettings(
                            user_id=user.id,
                            timezone="Asia/Shanghai",
                            notification_email=email,
                            email_enabled=False,
                            feishu_enabled=False,
                            webhook_enabled=False,
                            default_remind_days=[7, 1, 0],
                        )
                    )
                secret, paths = _set_totp(db, user, settings, crypto)
                audit(db, "init_user", user_id=user.id, metadata={"email_domain": email.split("@")[-1]})
                db.commit()
                print(f"user created: {email}")
                print(f"totp_uri_file: {paths[0]}")
                print(f"totp_qr_file: {paths[1]}")
                print("Scan the QR file with your authenticator, then delete the one-time files.")
                return 0

            changed = False
            if args.reset_password:
                password = _validate_password(settings.admin_password)
                user.password_hash = hash_password(password)
                user.updated_at = datetime.now(timezone.utc)
                revoked = _revoke_sessions(db, user.id)
                _consume_challenges(db, user.id)
                audit(db, "reset_password", user_id=user.id, metadata={"revoked_sessions": revoked})
                changed = True
                print(f"password reset for user; revoked sessions: {revoked}")
            if args.reset_totp:
                secret, paths = _set_totp(db, user, settings, crypto)
                withdrawn = _revoke_sessions(db, user.id)
                _consume_challenges(db, user.id)
                audit(db, "reset_totp", user_id=user.id, metadata={"revoked_sessions": withdrawn})
                changed = True
                print(f"totp reset for user; revoked sessions: {withdrawn}")
                print(f"totp_uri_file: {paths[0]}")
                print(f"totp_qr_file: {paths[1]}")
            if not changed:
                print(f"user already exists: {user.email}; no changes made")
            else:
                db.commit()
            return 0
    except (ScriptError, ConfigError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"error: {type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
