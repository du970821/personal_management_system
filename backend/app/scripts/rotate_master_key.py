from __future__ import annotations

import argparse
import sys

from sqlalchemy import select

from ..config import ConfigError, get_settings
from ..db import get_session_factory
from ..errors import VaultDecryptFailed, VaultKeyUnavailable
from ..models import User, VaultItem
from ..security.crypto import VaultCrypto
from ..serializers import audit
from .common import ScriptError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rotate vault master key (re-wrap DEKs and TOTP seeds)")
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--verify", action="store_true", help="Only verify all records decrypt with current configuration")
    args = parser.parse_args(argv)
    try:
        settings = get_settings()
        settings.validate_runtime_secrets()
        crypto = VaultCrypto.from_settings(settings)
        current = crypto.current_version
        session_factory = get_session_factory()
        rewrapped = 0
        totp_migrated = 0
        verified = 0
        with session_factory() as db:
            if not args.verify:
                while True:
                    rows = db.scalars(
                        select(VaultItem).where(VaultItem.key_version != current).limit(args.batch_size)
                    ).all()
                    if not rows:
                        break
                    for item in rows:
                        wrapped, nonce, version = crypto.rewrap_dek(
                            item_id=str(item.id),
                            user_id=str(item.user_id),
                            wrapped_dek=item.wrapped_dek,
                            dek_nonce=item.dek_nonce,
                            old_version=item.key_version,
                        )
                        item.wrapped_dek = wrapped
                        item.dek_nonce = nonce
                        item.key_version = version
                        rewrapped += 1
                    db.commit()
                while True:
                    users = db.scalars(
                        select(User).where(
                            User.totp_enabled.is_(True),
                            User.totp_key_version.is_not(None),
                            User.totp_key_version != current,
                        )
                    ).all()
                    if not users:
                        break
                    for user in users:
                        ciphertext, nonce, version = crypto.reencrypt_totp(
                            user_id=str(user.id),
                            ciphertext=user.totp_ciphertext,
                            nonce=user.totp_nonce,
                            key_version=user.totp_key_version,
                        )
                        user.totp_ciphertext = ciphertext
                        user.totp_nonce = nonce
                        user.totp_key_version = version
                        totp_migrated += 1
                    db.commit()
                audit(
                    db,
                    "rotate_master_key",
                    metadata={
                        "from_versions": crypto.available_versions,
                        "to_version": current,
                        "vault_items": rewrapped,
                        "totp_seeds": totp_migrated,
                    },
                )
                db.commit()

            items = db.scalars(select(VaultItem)).all()
            for item in items:
                if item.key_version != current:
                    raise ScriptError("not all vault items use the current key version")
                crypto.decrypt_payload(
                    item_id=str(item.id),
                    user_id=str(item.user_id),
                    ciphertext=item.ciphertext,
                    nonce=item.nonce,
                    wrapped_dek=item.wrapped_dek,
                    dek_nonce=item.dek_nonce,
                    key_version=item.key_version,
                    payload_version=item.payload_version,
                    alg=item.alg,
                )
                verified += 1
            for user in db.scalars(select(User).where(User.totp_enabled.is_(True))).all():
                if user.totp_key_version != current:
                    raise ScriptError("not all TOTP seeds use the current key version")
                crypto.decrypt_totp(
                    user_id=str(user.id),
                    ciphertext=user.totp_ciphertext,
                    nonce=user.totp_nonce,
                    key_version=user.totp_key_version,
                )
                verified += 1
        print(f"rewrapped_vault_items={rewrapped} migrated_totp_seeds={totp_migrated} verified_records={verified}")
        return 0
    except (ScriptError, ConfigError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except VaultKeyUnavailable:
        print("error: required key version unavailable", file=sys.stderr)
        return 3
    except VaultDecryptFailed:
        print("error: decrypt verification failed", file=sys.stderr)
        return 4
    except Exception as exc:
        print(f"error: {type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
