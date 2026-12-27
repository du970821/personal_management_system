from __future__ import annotations

from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from argon2.low_level import Type

# Argon2id with the parameters required by the specification (64 MiB, t=3, p=4).
_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)


def hash_password(password: str) -> str:
    return _HASHER.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    if not password_hash:
        return False
    try:
        return bool(_HASHER.verify(password_hash, password))
    except (VerifyMismatchError, InvalidHashError, ValueError):
        return False


@lru_cache
def dummy_hash() -> str:
    return _HASHER.hash("virtual-password-for-timing-only")


def verify_dummy(password: str) -> None:
    try:
        _HASHER.verify(dummy_hash(), password)
    except Exception:
        pass


def needs_rehash(password_hash: str) -> bool:
    try:
        return bool(_HASHER.check_needs_rehash(password_hash))
    except Exception:
        return False
