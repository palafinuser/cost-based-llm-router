import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken


class EncryptionConfigError(Exception):
    """Raised when the master encryption key is missing, invalid, or decryption fails."""


def mask_api_key(api_key: str) -> str:
    """Return a safe masked hint without exposing the secret."""
    clean = api_key.strip()
    if len(clean) <= 4:
        return "••••"
    if len(clean) <= 8:
        return f"••••{clean[-4:]}"
    prefix = clean[:3] if clean[:3].isascii() and clean[:3].isalnum() else ""
    return f"{prefix}••••{clean[-4:]}" if prefix else f"••••{clean[-4:]}"


class SecretEncryptor:
    """Authenticated symmetric encryption (Fernet: AES-128-CBC + HMAC-SHA256)."""

    def __init__(self, master_key: str | None) -> None:
        if not master_key or not master_key.strip():
            raise EncryptionConfigError(
                "PROVIDER_ENCRYPTION_KEY is not configured. Set a Fernet key in .env to store API keys."
            )
        raw = master_key.strip()
        try:
            self._fernet = Fernet(raw.encode("utf-8"))
        except Exception:
            # Allow arbitrary non-empty passphrase by deriving a deterministic 32-byte Fernet key.
            digest = hashlib.sha256(raw.encode("utf-8")).digest()
            derived = base64.urlsafe_b64encode(digest)
            self._fernet = Fernet(derived)

    def encrypt(self, plaintext: str) -> str:
        if not plaintext or not plaintext.strip():
            raise ValueError("Cannot encrypt an empty API key.")
        return self._fernet.encrypt(plaintext.strip().encode("utf-8")).decode("utf-8")

    def decrypt(self, ciphertext: str) -> str:
        try:
            return self._fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
        except InvalidToken as exc:
            raise EncryptionConfigError(
                "Failed to decrypt stored API key with the configured PROVIDER_ENCRYPTION_KEY."
            ) from exc
