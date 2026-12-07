"""Local secret encryption vault using standard-library cryptography primitives.

Provides authenticated encryption (`enc:v1:<nonce_b64>.<cipher_b64>.<mac_b64>`)
backed by a machine-local key file or ``ELEVATOR_MONITOR_SECRET_KEY`` env var,
allowing sensitive runtime secrets (RTSP credentials, SMS/voice API keys, etc.)
to stay encrypted at rest without external binary dependencies.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import threading


VAULT_KEY_ENV = "ELEVATOR_MONITOR_SECRET_KEY"
VAULT_PREFIX = "enc:v1:"


def mask_secret(value: str | None) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if text.startswith(VAULT_PREFIX):
        return "******"
    if len(text) <= 4:
        return "*" * len(text)
    if len(text) <= 8:
        return f"{text[:1]}{'*' * (len(text) - 2)}{text[-1:]}"
    return f"{text[:3]}***{text[-3:]}"


def is_encrypted_value(value: str | None) -> bool:
    return str(value or "").startswith(VAULT_PREFIX)


class SecretVault:
    """Authenticated stream cipher vault (SHA-256 CTR + HMAC-SHA256)."""

    def __init__(self, runtime_root: Path | str):
        self.runtime_root = Path(runtime_root)
        self.key_file = self.runtime_root / "data" / ".vault.key"
        self._lock = threading.Lock()

    def _load_or_create_master_key(self) -> bytes:
        env_secret = str(os.environ.get(VAULT_KEY_ENV, "") or "").strip()
        if env_secret:
            return hashlib.sha256(env_secret.encode("utf-8")).digest()

        with self._lock:
            self.key_file.parent.mkdir(parents=True, exist_ok=True)
            if self.key_file.is_file():
                raw = self.key_file.read_bytes().strip()
                if raw:
                    try:
                        decoded = base64.urlsafe_b64decode(raw)
                        if len(decoded) >= 32:
                            return decoded[:32]
                    except Exception:
                        return hashlib.sha256(raw).digest()

            key = secrets.token_bytes(32)
            encoded = base64.urlsafe_b64encode(key)
            tmp_key_path = self.key_file.parent / f".vault.key.{os.getpid()}.{threading.get_ident()}.tmp"
            tmp_key_path.write_bytes(encoded)
            try:
                try:
                    os.link(tmp_key_path, self.key_file)
                    return key
                except FileExistsError:
                    pass
                except OSError:
                    fd = os.open(str(self.key_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                    with os.fdopen(fd, "wb") as fh:
                        fh.write(encoded)
                    return key
            except FileExistsError:
                pass
            finally:
                tmp_key_path.unlink(missing_ok=True)

            if self.key_file.is_file():
                raw = self.key_file.read_bytes().strip()
                if raw:
                    try:
                        decoded = base64.urlsafe_b64decode(raw)
                        if len(decoded) >= 32:
                            return decoded[:32]
                    except Exception:
                        return hashlib.sha256(raw).digest()
            return key

    def _derive_subkeys(self) -> tuple[bytes, bytes]:
        master = self._load_or_create_master_key()
        enc_key = hmac.new(master, b"elevator-vault-enc-v1", hashlib.sha256).digest()
        mac_key = hmac.new(master, b"elevator-vault-mac-v1", hashlib.sha256).digest()
        return enc_key, mac_key

    @staticmethod
    def _keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
        out = bytearray()
        counter = 0
        while len(out) < length:
            block = hashlib.sha256(enc_key + nonce + counter.to_bytes(8, "big")).digest()
            out.extend(block)
            counter += 1
        return bytes(out[:length])

    def encrypt(self, plaintext: str | None) -> str:
        text = str(plaintext or "")
        if not text:
            return ""
        if text.startswith(VAULT_PREFIX):
            return text

        enc_key, mac_key = self._derive_subkeys()
        nonce = secrets.token_bytes(16)
        raw = text.encode("utf-8")
        stream = self._keystream(enc_key, nonce, len(raw))
        cipher = bytes(a ^ b for a, b in zip(raw, stream))
        mac = hmac.new(mac_key, nonce + cipher, hashlib.sha256).digest()
        return (
            f"{VAULT_PREFIX}"
            f"{base64.urlsafe_b64encode(nonce).decode('ascii')}."
            f"{base64.urlsafe_b64encode(cipher).decode('ascii')}."
            f"{base64.urlsafe_b64encode(mac).decode('ascii')}"
        )

    def decrypt(self, token: str | None) -> str:
        text = str(token or "")
        if not text:
            return ""
        if not text.startswith(VAULT_PREFIX):
            # Pass through legacy plaintext secrets transparently.
            return text

        payload = text[len(VAULT_PREFIX) :]
        parts = payload.split(".")
        if len(parts) != 3:
            raise ValueError("invalid_encrypted_secret_format")

        nonce = base64.urlsafe_b64decode(parts[0].encode("ascii"))
        cipher = base64.urlsafe_b64decode(parts[1].encode("ascii"))
        mac = base64.urlsafe_b64decode(parts[2].encode("ascii"))

        enc_key, mac_key = self._derive_subkeys()
        expected_mac = hmac.new(mac_key, nonce + cipher, hashlib.sha256).digest()
        if not hmac.compare_digest(mac, expected_mac):
            raise ValueError("secret_authentication_failed")

        stream = self._keystream(enc_key, nonce, len(cipher))
        raw = bytes(a ^ b for a, b in zip(cipher, stream))
        return raw.decode("utf-8")
