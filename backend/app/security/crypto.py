from __future__ import annotations

import json
import os
import secrets
from dataclasses import dataclass
from typing import Any

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from ..config import Settings, decode_master_key
from ..errors import VaultDecryptFailed, VaultKeyUnavailable

VAULT_ALG = "AES-256-GCM"
VAULT_PAYLOAD_VERSION = 1


def _derive(master: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(master)


def derive_kek(master: bytes) -> bytes:
    return _derive(master, b"pms-vault-kek-v1")


def derive_totp_kek(master: bytes) -> bytes:
    return _derive(master, b"pms-totp-kek-v1")


def _aad_payload(item_id: str, payload_version: int) -> bytes:
    return f"pms-vault-payload:v1:{item_id}:{payload_version}".encode()


def _aad_dek(key_version: int, user_id: str, item_id: str) -> bytes:
    return f"pms-vault-dek:v1:{key_version}:{user_id}:{item_id}".encode()


def _totp_aad(user_id: str, key_version: int) -> bytes:
    return f"pms-totp:v1:{user_id}:{key_version}".encode()


@dataclass
class EncryptedPayload:
    ciphertext: bytes
    nonce: bytes
    wrapped_dek: bytes
    dek_nonce: bytes
    key_version: int
    has_note: bool


class VaultCrypto:
    """Envelope encryption helper backed by master keys loaded from env."""

    def __init__(self, settings: Settings) -> None:
        raw_keys = settings.vault_keys()
        self.current_version = settings.vault_master_key_version
        self.available_versions = sorted(raw_keys.keys())
        self._keys = raw_keys
        self._keks = {v: derive_kek(k) for v, k in raw_keys.items()}
        self._totp_keks = {v: derive_totp_kek(k) for v, k in raw_keys.items()}

    @classmethod
    def from_settings(cls, settings: Settings) -> "VaultCrypto":
        return cls(settings)

    @classmethod
    def from_env(cls, settings: Settings) -> "VaultCrypto":
        return cls(settings)

    def _kek(self, version: int) -> bytes:
        try:
            return self._keks[version]
        except KeyError as exc:
            raise VaultKeyUnavailable("key version unavailable") from exc

    def _totp_kek(self, version: int) -> bytes:
        try:
            return self._totp_keks[version]
        except KeyError as exc:
            raise VaultKeyUnavailable("key version unavailable") from exc

    def encrypt_payload(
        self,
        *,
        item_id: str,
        user_id: str,
        secret: str,
        note: str | None,
        payload_version: int = VAULT_PAYLOAD_VERSION,
    ) -> EncryptedPayload:
        dek = secrets.token_bytes(32)
        nonce = secrets.token_bytes(12)
        payload = json.dumps({"secret": secret, "note": note}, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
        ciphertext = AESGCM(dek).encrypt(nonce, payload, _aad_payload(item_id, payload_version))
        dek_nonce = secrets.token_bytes(12)
        aad = _aad_dek(self.current_version, user_id, item_id)
        wrapped_dek = AESGCM(self._kek(self.current_version)).encrypt(dek_nonce, dek, aad)
        return EncryptedPayload(
            ciphertext=ciphertext,
            nonce=nonce,
            wrapped_dek=wrapped_dek,
            dek_nonce=dek_nonce,
            key_version=self.current_version,
            has_note=bool(note),
        )

    def decrypt_payload(
        self,
        *,
        item_id: str,
        user_id: str,
        ciphertext: bytes,
        nonce: bytes,
        wrapped_dek: bytes,
        dek_nonce: bytes,
        key_version: int,
        payload_version: int,
        alg: str,
    ) -> tuple[str, str | None]:
        if alg != VAULT_ALG:
            raise VaultDecryptFailed("unsupported algorithm")
        if payload_version != VAULT_PAYLOAD_VERSION:
            raise VaultDecryptFailed("unsupported payload version")
        if len(wrapped_dek) == 0 or len(ciphertext) == 0 or len(nonce) != 12 or len(dek_nonce) != 12:
            raise VaultDecryptFailed("malformed ciphertext")
        try:
            dek = AESGCM(self._kek(key_version)).decrypt(
                dek_nonce, wrapped_dek, _aad_dek(key_version, user_id, item_id)
            )
        except VaultKeyUnavailable:
            raise
        except Exception as exc:
            raise VaultDecryptFailed("dek unwrap failed") from exc
        if len(dek) != 32:
            raise VaultDecryptFailed("invalid dek length")
        try:
            plaintext = AESGCM(dek).decrypt(nonce, ciphertext, _aad_payload(item_id, payload_version))
        except Exception as exc:
            raise VaultDecryptFailed("payload decrypt failed") from exc
        try:
            data = json.loads(plaintext.decode("utf-8"))
        except Exception as exc:
            raise VaultDecryptFailed("payload decode failed") from exc
        if not isinstance(data, dict) or not isinstance(data.get("secret"), str):
            raise VaultDecryptFailed("payload schema invalid")
        note = data.get("note")
        if note is not None and not isinstance(note, str):
            raise VaultDecryptFailed("payload note invalid")
        return data["secret"], note

    def rewrap_dek(
        self,
        *,
        item_id: str,
        user_id: str,
        wrapped_dek: bytes,
        dek_nonce: bytes,
        old_version: int,
    ) -> tuple[bytes, bytes, int]:
        try:
            dek = AESGCM(self._kek(old_version)).decrypt(
                dek_nonce, wrapped_dek, _aad_dek(old_version, user_id, item_id)
            )
        except VaultKeyUnavailable:
            raise
        except Exception as exc:
            raise VaultDecryptFailed("dek unwrap failed") from exc
        new_nonce = secrets.token_bytes(12)
        new_wrapped = AESGCM(self._kek(self.current_version)).encrypt(
            new_nonce, dek, _aad_dek(self.current_version, user_id, item_id)
        )
        return new_wrapped, new_nonce, self.current_version

    def encrypt_totp(self, *, user_id: str, secret_b32: str) -> tuple[bytes, bytes, int]:
        nonce = secrets.token_bytes(12)
        version = self.current_version
        ciphertext = AESGCM(self._totp_kek(version)).encrypt(
            nonce, secret_b32.encode("utf-8"), _totp_aad(user_id, version)
        )
        return ciphertext, nonce, version

    def decrypt_totp(self, *, user_id: str, ciphertext: bytes, nonce: bytes, key_version: int) -> str:
        try:
            plaintext = AESGCM(self._totp_kek(key_version)).decrypt(
                nonce, ciphertext, _totp_aad(user_id, key_version)
            )
        except VaultKeyUnavailable:
            raise
        except Exception as exc:
            raise VaultDecryptFailed("totp decrypt failed") from exc
        try:
            return plaintext.decode("utf-8")
        except Exception as exc:
            raise VaultDecryptFailed("totp decode failed") from exc

    def reencrypt_totp(
        self, *, user_id: str, ciphertext: bytes, nonce: bytes, key_version: int
    ) -> tuple[bytes, bytes, int]:
        secret = self.decrypt_totp(
            user_id=user_id, ciphertext=ciphertext, nonce=nonce, key_version=key_version
        )
        return self.encrypt_totp(user_id=user_id, secret_b32=secret)

    def verify_key(self) -> None:
        # sanity check: decode all configured keys
        for version in self.available_versions:
            if version not in self._keys:
                raise VaultKeyUnavailable("key version unavailable")


def random_master_key_b64() -> str:
    import base64

    return base64.b64encode(os.urandom(32)).decode("ascii")
