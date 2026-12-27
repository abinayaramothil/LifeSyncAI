"""Security utilities: Fernet token encryption, OAuth PKCE/state, and webhook HMAC verification."""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from app.config import BASE_DIR, settings

logger = logging.getLogger("lifesync.security")

_DEV_KEY_PATH = BASE_DIR / ".lifesync_dev_key"


def _derive_fernet_key(raw_key: str) -> bytes:
    """Accept either a valid Fernet key or derive one deterministically from a passphrase."""
    candidate = raw_key.encode("utf-8")
    try:
        Fernet(candidate)
        return candidate
    except Exception:
        digest = hashlib.sha256(candidate).digest()
        return base64.urlsafe_b64encode(digest)


def _get_fernet() -> Fernet:
    """Return a Fernet instance backed by TOKEN_ENCRYPTION_KEY (or a local dev key file)."""
    configured = settings.TOKEN_ENCRYPTION_KEY
    if configured:
        return Fernet(_derive_fernet_key(configured))

    if settings.APP_ENV == "production":
        raise RuntimeError(
            "TOKEN_ENCRYPTION_KEY must be configured in production to encrypt OAuth tokens."
        )

    # Local development fallback: persist a random gitignored Fernet key so restarts can
    # decrypt previously stored OAuth tokens without ever storing tokens in plaintext.
    if _DEV_KEY_PATH.exists():
        stored = _DEV_KEY_PATH.read_text(encoding="utf-8").strip()
        if stored:
            return Fernet(_derive_fernet_key(stored))

    generated = Fernet.generate_key()
    try:
        _DEV_KEY_PATH.write_text(generated.decode("ascii"), encoding="utf-8")
        logger.warning(
            "TOKEN_ENCRYPTION_KEY not set; generated local development key at %s. "
            "Set TOKEN_ENCRYPTION_KEY in backend/.env for production.",
            _DEV_KEY_PATH.name,
        )
    except OSError:
        logger.warning(
            "TOKEN_ENCRYPTION_KEY not set and dev key file could not be persisted; "
            "using ephemeral key for this process."
        )
    return Fernet(generated)


def encrypt_secret(plaintext: str | None) -> str | None:
    """Encrypt a sensitive string (e.g., OAuth access/refresh token) using Fernet."""
    if plaintext is None or plaintext == "":
        return None
    fernet = _get_fernet()
    return fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(ciphertext: str | None) -> str | None:
    """Decrypt a Fernet-encrypted token. Raises ValueError if key mismatch or tampered."""
    if ciphertext is None or ciphertext == "":
        return None
    fernet = _get_fernet()
    try:
        return fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError(
            "Stored OAuth token could not be decrypted. Please reconnect the account."
        ) from exc


def generate_oauth_state() -> str:
    """Generate a cryptographically secure URL-safe OAuth state parameter."""
    return secrets.token_urlsafe(32)


def generate_pkce_pair() -> tuple[str, str]:
    """Generate a PKCE (code_verifier, code_challenge) pair using S256."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def verify_hmac_sha256_signature(
    payload_bytes: bytes,
    signature_header: str | None,
    app_secret: str,
) -> bool:
    """Verify Meta/WhatsApp X-Hub-Signature-256 header using constant-time comparison."""
    if not signature_header or not app_secret:
        return False
    if not signature_header.startswith("sha256="):
        return False
    provided = signature_header[len("sha256=") :].strip().lower()
    expected = hmac.new(
        app_secret.encode("utf-8"),
        payload_bytes,
        hashlib.sha256,
    ).hexdigest().lower()
    return hmac.compare_digest(provided, expected)


def hash_payload(payload_bytes: bytes) -> str:
    """Compute a SHA-256 hex digest of a webhook payload for auditing/deduplication."""
    return hashlib.sha256(payload_bytes).hexdigest()
