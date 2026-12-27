from __future__ import annotations

import time

import pyotp

STEP_SECONDS = 30
VALID_WINDOW = 1


def generate_secret() -> str:
    # 160-bit random base32 secret
    return pyotp.random_base32(length=32)


def provisioning_uri(secret: str, email: str, issuer: str = "PMS") -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=issuer)


def verify_code(secret: str, code: str, *, last_used_step: int | None = None, check_replay: bool = True) -> int | None:
    """Return the matched time step, or None.

    With check_replay=True only a step strictly greater than last_used_step is accepted.
    """
    if not code or not code.isdigit() or len(code) != 6:
        return None
    totp = pyotp.TOTP(secret)
    current = int(time.time()) // STEP_SECONDS
    matched: int | None = None
    for step in range(current - VALID_WINDOW, current + VALID_WINDOW + 1):
        if totp.generate_otp(step) == code:
            matched = step
            break
    if matched is None:
        return None
    if check_replay and last_used_step is not None and matched <= last_used_step:
        return None
    return matched
