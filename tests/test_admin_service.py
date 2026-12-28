from datetime import UTC, datetime

import pyotp
from cryptography.fernet import Fernet
import pytest

from app.core.config import settings
from app.modules.admin.service import (
    encrypt_mfa_secret,
    hash_admin_password,
    verify_admin_password,
    verify_mfa_code,
)


def test_admin_password_uses_argon2id_and_rejects_short_password():
    with pytest.raises(ValueError):
        hash_admin_password("too-short")
    stored = hash_admin_password("a-long-admin-password-2026")
    assert stored.startswith("$argon2id$")
    assert verify_admin_password(stored, "a-long-admin-password-2026")
    assert not verify_admin_password(stored, "wrong-password")


def test_mfa_secret_is_encrypted_and_totp_is_verified(monkeypatch):
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setattr(settings, "admin_mfa_encryption_key", key)
    secret = pyotp.random_base32()
    encrypted = encrypt_mfa_secret(secret)
    assert secret not in encrypted
    now = datetime.now(UTC)
    code = pyotp.TOTP(secret).at(now)
    assert verify_mfa_code(encrypted, code, at=now)
    assert not verify_mfa_code(encrypted, "000000", at=now)
