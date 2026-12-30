"""Tests for dashboard authentication helpers in src/auth.py."""

import pytest

from src.auth import hash_password, verify_admin_credentials


def test_verify_admin_credentials_default_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Default admin/admin credentials should authenticate when configured."""
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "admin")
    monkeypatch.delenv("ADMIN_PASSWORD_HASH", raising=False)

    assert verify_admin_credentials("admin", "admin") is True
    assert verify_admin_credentials("admin", "wrong") is False
    assert verify_admin_credentials("user", "admin") is False
    assert verify_admin_credentials("", "") is False


def test_verify_admin_credentials_with_pbkdf2_hash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ADMIN_PASSWORD_HASH should take precedence and verify PBKDF2 hashes."""
    encoded = hash_password("s3cret-pass!")
    monkeypatch.setenv("ADMIN_USERNAME", "coach")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", encoded)
    monkeypatch.setenv("ADMIN_PASSWORD", "ignored")

    assert verify_admin_credentials("coach", "s3cret-pass!") is True
    assert verify_admin_credentials("coach", "ignored") is False
    assert verify_admin_credentials("admin", "s3cret-pass!") is False


def test_verify_admin_credentials_rejects_malformed_hash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Malformed ADMIN_PASSWORD_HASH must fail closed."""
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", "not-a-valid-hash")

    assert verify_admin_credentials("admin", "admin") is False
