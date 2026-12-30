"""Authentication helpers for SportTrack dashboard access (no Streamlit import)."""

import hashlib
import hmac
import os
from pathlib import Path
import secrets

_HASH_PREFIX = "pbkdf2_sha256"
_ITERATIONS = 100_000


def _load_dotenv(env_path: Path | None = None) -> None:
    """Populate os.environ from a local .env file without overriding existing vars."""
    path = env_path or (Path(__file__).resolve().parent.parent / ".env")
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


def hash_password(password: str, salt: bytes | None = None) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256.

    Args:
        password: Plain-text password to hash.
        salt: Optional 16-byte salt; generated randomly if omitted.

    Returns:
        Formatted string ``pbkdf2_sha256$<iterations>$<salt_hex>$<digest_hex>``.
    """
    salt_bytes = salt if salt is not None else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_bytes,
        _ITERATIONS,
    )
    return f"{_HASH_PREFIX}${_ITERATIONS}${salt_bytes.hex()}${digest.hex()}"


def _verify_hash(password: str, encoded: str) -> bool:
    """Verify a password against a PBKDF2-HMAC-SHA256 encoded hash."""
    try:
        prefix, iter_str, salt_hex, digest_hex = encoded.split("$", 3)
        if prefix != _HASH_PREFIX:
            return False
        iterations = int(iter_str)
        salt_bytes = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (ValueError, TypeError):
        return False

    actual = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_bytes,
        iterations,
    )
    return hmac.compare_digest(actual, expected)


def verify_admin_credentials(username: str, password: str) -> bool:
    """Verify dashboard credentials against environment configuration.

    Reads ``ADMIN_USERNAME`` (default ``"admin"``) and either
    ``ADMIN_PASSWORD_HASH`` (PBKDF2 format) or ``ADMIN_PASSWORD`` (default
    ``"admin"`` when neither is set).

    Args:
        username: Submitted username.
        password: Submitted password.

    Returns:
        True if credentials match, False otherwise.
    """
    if not username or not password:
        return False

    _load_dotenv()
    expected_user = os.getenv("ADMIN_USERNAME", "admin").strip()
    if not hmac.compare_digest(username.strip(), expected_user):
        return False

    password_hash = os.getenv("ADMIN_PASSWORD_HASH", "").strip()
    if password_hash:
        return _verify_hash(password, password_hash)

    expected_password = os.getenv("ADMIN_PASSWORD", "admin")
    return hmac.compare_digest(password, expected_password)
