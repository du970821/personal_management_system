from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

from sqlalchemy import func, select, update

from ..config import ConfigError, get_settings
from ..db import get_session_factory
from ..models import Session as SessionModel, User
from ..schemas import validate_password_policy
from ..security.passwords import hash_password
from ..serializers import audit
from .common import ScriptError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reset password for a PMS user")
    parser.add_argument("--email", default=None)
    parser.add_argument("--reset-password", action="store_true")
    parser.add_argument("--reset-totp", action="store_true")
    args = parser.parse_args(argv)
    if args.reset_totp:
        print("error: TOTP 已移除，请使用 --reset-password 重置密码", file=sys.stderr)
        return 2
    try:
        settings = get_settings()
        email = (args.email or settings.admin_email or "").strip().lower()
        if not email:
            raise ScriptError("缺少目标邮箱（--email 或 ADMIN_EMAIL）")
        password = settings.admin_password
        try:
            password = validate_password_policy(password)
        except ValueError as exc:
            raise ScriptError(f"ADMIN_PASSWORD 不合规：{exc}") from exc
        with get_session_factory()() as db:
            user = db.scalars(select(User).where(func.lower(User.email) == email)).first()
            if user is None:
                raise ScriptError("用户不存在")
            now = datetime.now(timezone.utc)
            user.password_hash = hash_password(password)
            user.updated_at = now
            revoked = db.execute(
                update(SessionModel)
                .where(SessionModel.user_id == user.id, SessionModel.revoked_at.is_(None))
                .values(revoked_at=now)
            ).rowcount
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
