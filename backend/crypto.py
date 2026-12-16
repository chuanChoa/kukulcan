"""Cifrado autenticado en reposo (Encrypt-then-MAC con HMAC-SHA256 CTR) para Kukulcán.

Utiliza exclusivamente la librería estándar de Python para derivar subclaves
independientes de cifrado y autenticación (PBKDF2-HMAC-SHA256 + HKDF-HMAC-SHA256)
y proteger datos sensibles en SQLite (CLABE, RFC, teléfono) con prefijo `enc:v1:`.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from pathlib import Path
from typing import Optional

from dotenv import dotenv_values

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_KEY_FILE = PROJECT_ROOT / ".kukulcan_key"
TOKEN_PREFIX = "enc:v1:"
_PBKDF2_SALT = b"kukulcan-at-rest-salt-v1"
_NONCE_LEN = 16
_TAG_LEN = 16


def _load_or_create_secret(key_file: Path = DEFAULT_KEY_FILE) -> bytes:
    env_secret = os.environ.get("KUKULCAN_ENCRYPTION_KEY", "").strip()
    if env_secret:
        return env_secret.encode("utf-8")

    env_path = PROJECT_ROOT / ".env"
    if env_path.is_file():
        env_vals = dotenv_values(env_path)
        dotenv_secret = str(env_vals.get("KUKULCAN_ENCRYPTION_KEY") or "").strip()
        if dotenv_secret:
            return dotenv_secret.encode("utf-8")

    if key_file.is_file():
        raw = key_file.read_text(encoding="utf-8").strip()
        if raw:
            return raw.encode("utf-8")

    generated = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    key_file.write_text(generated, encoding="utf-8")
    try:
        os.chmod(key_file, 0o600)
    except OSError:
        pass
    return generated.encode("utf-8")


class FieldCipher:
    """Cifrador autenticado para campos sensibles almacenados en SQLite."""

    def __init__(
        self,
        secret: Optional[bytes | str] = None,
        key_file: Path = DEFAULT_KEY_FILE,
    ) -> None:
        if isinstance(secret, str):
            raw_secret = secret.encode("utf-8")
        elif isinstance(secret, (bytes, bytearray)):
            raw_secret = bytes(secret)
        else:
            raw_secret = _load_or_create_secret(key_file=key_file)

        master = hashlib.pbkdf2_hmac(
            "sha256",
            raw_secret,
            _PBKDF2_SALT,
            200_000,
            dklen=32,
        )
        self._k_enc = hmac.new(master, b"enc-subkey-v1", hashlib.sha256).digest()
        self._k_mac = hmac.new(master, b"mac-subkey-v1", hashlib.sha256).digest()

    @staticmethod
    def is_encrypted(value: Optional[str]) -> bool:
        return bool(value) and str(value).startswith(TOKEN_PREFIX)

    def _keystream(self, nonce: bytes, length: int) -> bytes:
        blocks: list[bytes] = []
        counter = 0
        produced = 0
        while produced < length:
            block = hmac.new(
                self._k_enc,
                nonce + counter.to_bytes(4, "big"),
                hashlib.sha256,
            ).digest()
            blocks.append(block)
            produced += len(block)
            counter += 1
        return b"".join(blocks)[:length]

    def encrypt(self, plaintext: Optional[str]) -> str:
        if not plaintext:
            return ""
        text = str(plaintext)
        if text.startswith(TOKEN_PREFIX):
            return text

        plain_bytes = text.encode("utf-8")
        nonce = secrets.token_bytes(_NONCE_LEN)
        stream = self._keystream(nonce, len(plain_bytes))
        ciphertext = bytes(a ^ b for a, b in zip(plain_bytes, stream))
        tag = hmac.new(
            self._k_mac,
            TOKEN_PREFIX.encode("ascii") + nonce + ciphertext,
            hashlib.sha256,
        ).digest()[:_TAG_LEN]
        packed = base64.urlsafe_b64encode(nonce + ciphertext + tag).decode("ascii")
        return f"{TOKEN_PREFIX}{packed}"

    def decrypt(self, token: Optional[str]) -> str:
        if not token:
            return ""
        text = str(token)
        if not text.startswith(TOKEN_PREFIX):
            return text

        encoded = text[len(TOKEN_PREFIX):]
        try:
            raw = base64.urlsafe_b64decode(encoded.encode("ascii"))
        except Exception as exc:
            raise ValueError("Fallo de integridad en dato cifrado.") from exc

        if len(raw) < _NONCE_LEN + _TAG_LEN:
            raise ValueError("Fallo de integridad en dato cifrado.")

        nonce = raw[:_NONCE_LEN]
        tag = raw[-_TAG_LEN:]
        ciphertext = raw[_NONCE_LEN:-_TAG_LEN]

        expected_tag = hmac.new(
            self._k_mac,
            TOKEN_PREFIX.encode("ascii") + nonce + ciphertext,
            hashlib.sha256,
        ).digest()[:_TAG_LEN]
        if not hmac.compare_digest(expected_tag, tag):
            raise ValueError("Fallo de integridad en dato cifrado.")

        stream = self._keystream(nonce, len(ciphertext))
        plain_bytes = bytes(a ^ b for a, b in zip(ciphertext, stream))
        return plain_bytes.decode("utf-8")
