from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

from sqlalchemy import func, select, update

from ..config import ConfigError, get_settings
from ..db import get_session_factory
from ..models import MfaChallenge, Session as SessionModel, User
from ..schemas import validate_password_policy
from ..security.crypto import VaultCrypto
from ..security.passwords import hash_password
from ..security.totp import generate_secret
from ..serializers import audit
from .common import ScriptError, write_totp_files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reset TOTP or password for the PMS user")
    parser.add_argument("--email", default=None)
    parser.add_argument("--reset-password", action="store_true")
    args = parser.parse_args(argv)
    try:
        settings = get_settings()
        settings.validate_runtime_secrets()
        email = (args.email or settings.admin_email or "").strip().lower()
        if not email:
            raise ScriptError("缺少目标邮箱（--email 或 ADMIN_EMAIL）")
        with get_session_factory()() as db:
            user = db.scalars(select(User).where(func.lower(User.email) == email)).first()
            if user is None:
                raise ScriptError("用户不存在")
            now = datetime.now(timezone.utc)
            if not args.reset_password:
                secret = generate_secret()
                crypto = VaultCrypto.from_settings(settings)
                ciphertext, nonce, version = crypto.encrypt_totp(
                    user_id=str(user.id), secret_b32=secret
                )
                user.totp_ciphertext = ciphertext
                user.totp_nonce = nonce
                user.totp_key_version = version
                user.totp_enabled = True
                user.totp_last_used_step = None
                user.updated_at = now
                paths = write_totp_files(user.email, secret, settings.totp_issuer)
                revoked = db.execute(
                    update(SessionModel)
                    .where(SessionModel.user_id == user.id, SessionModel.revoked_at.is_(None))
                    .values(revoked_at=now)
                ).rowcount
                db.execute(
                    update(MfaChallenge)
                    .where(MfaChallenge.user_id == user.id, MfaChallenge.consumed_at.is_(None))
                    .values(consumed_at=now)
                )
                audit(db, "reset_totp", user_id=user.id, metadata={"revoked_sessions": int(revoked or 0)})
                db.commit()
                print(f"totp reset; revoked sessions: {int(revoked or 0)}")
                print(f"totp_uri_file: {paths[0]}")
                print(f"totp_qr_file: {paths[1]}")
            else:
                password = settings.admin_password
                try:
                    password = validate_password_policy(password)
                except ValueError as exc:
                    raise ScriptError(f"ADMIN_PASSWORD 不合规：{exc}") from exc
                user.password_hash = hash_password(password)
                user.updated_at = now
                revoked = db.execute(
                    update(SessionModel)
                    .where(SessionModel.user_id == user.id, SessionModel.revoked_at.is_(None))
                    .values(revoked_at=now)
                ).rowcount
                db.execute(
                    update(MfaChallenge)
                    .where(MfaChallenge.user_id == user.id, MfaChallenge.consumed_at.is_(None))
                    .values(consumed_at=now)
                )
                audit(db, "reset_password", user_id=user.id, metadata={"revoked_sessions": int(revoked or 0)})
                db.commit()
                print(f"password reset; revoked sessions: {int(revoked or 0)}")
            return 0
    except (ScriptError, ConfigError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"error: {type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
