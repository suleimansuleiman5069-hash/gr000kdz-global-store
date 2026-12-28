"""Authentication and authorization primitives for GR000KdZ administrators."""
from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.modules.admin.models import AdminRolePermission, AdminSession, AdminUser, AdminUserPermissionOverride

_password_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2, hash_len=32, salt_len=16)
ADMIN_SESSION_HOURS = 8


def hash_admin_password(password: str) -> str:
    if len(password) < 14 or len(password) > 256:
        raise ValueError("Administrator passwords must contain 14 to 256 characters")
    return _password_hasher.hash(password)


def verify_admin_password(password_hash: str, password: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError, ValueError):
        return False


def _mfa_fernet() -> Fernet:
    key = settings.admin_mfa_encryption_key
    if not key:
        raise RuntimeError("ADMIN_MFA_ENCRYPTION_KEY is not configured")
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        raise RuntimeError("ADMIN_MFA_ENCRYPTION_KEY must be a valid Fernet key") from None


def encrypt_mfa_secret(secret: str) -> str:
    if not secret or len(secret) > 128:
        raise ValueError("Invalid MFA secret")
    return _mfa_fernet().encrypt(secret.encode("utf-8")).decode("ascii")


def verify_mfa_code(encrypted_secret: str, code: str, *, at: datetime | None = None) -> bool:
    if len(code) != 6 or not code.isdigit():
        return False
    try:
        secret = _mfa_fernet().decrypt(encrypted_secret.encode("ascii")).decode("utf-8")
        timestamp = (at or datetime.now(UTC)).timestamp()
        return pyotp.TOTP(secret).verify(code, for_time=timestamp, valid_window=1)
    except (InvalidToken, ValueError, UnicodeError):
        return False


async def create_admin_session(session: AsyncSession, user: AdminUser) -> AdminSession:
    raw_nonce = secrets.token_urlsafe(32)
    record = AdminSession(
        user_id=user.id,
        token_hash=hashlib.sha256(raw_nonce.encode("utf-8")).hexdigest(),
        expires_at=datetime.now(UTC) + timedelta(hours=ADMIN_SESSION_HOURS),
    )
    session.add(record)
    user.last_login_at = datetime.now(UTC)
    return record


async def active_admin_session(session: AsyncSession, telegram_user_id: int) -> AdminSession | None:
    now = datetime.now(UTC)
    statement = (
        select(AdminSession)
        .join(AdminUser, AdminUser.id == AdminSession.user_id)
        .where(
            AdminUser.telegram_user_id == telegram_user_id,
            AdminUser.status == "active",
            AdminSession.revoked_at.is_(None),
            AdminSession.expires_at > now,
        )
        .order_by(AdminSession.created_at.desc())
        .limit(1)
    )
    return await session.scalar(statement)


async def has_admin_permission(
    session: AsyncSession, user_id: UUID, permission_code: str
) -> bool:
    override = await session.scalar(
        select(AdminUserPermissionOverride.effect).where(
            AdminUserPermissionOverride.user_id == user_id,
            AdminUserPermissionOverride.permission_code == permission_code,
        )
    )
    if override == "deny":
        return False
    if override == "allow":
        return True
    role_permission = select(AdminRolePermission.permission_code).join(
        AdminRolePermission, AdminRolePermission.role_id == AdminRolePermission.role_id
    )
    # Resolve role membership explicitly; this avoids trusting client-supplied role claims.
    from app.modules.admin.models import AdminUserRole
    statement = (
        select(AdminRolePermission.permission_code)
        .join(AdminUserRole, AdminUserRole.role_id == AdminRolePermission.role_id)
        .where(AdminUserRole.user_id == user_id, AdminRolePermission.permission_code == permission_code)
        .limit(1)
    )
    return await session.scalar(statement) is not None


async def authenticate_admin(
    session: AsyncSession, *, telegram_user_id: int, password: str, mfa_code: str
) -> AdminUser | None:
    user = await session.scalar(
        select(AdminUser).where(
            AdminUser.telegram_user_id == telegram_user_id,
            AdminUser.status == "active",
        )
    )
    if user is None or not user.password_hash or not user.mfa_enabled or not user.mfa_secret_ciphertext:
        return None
    if not verify_admin_password(user.password_hash, password):
        return None
    if not verify_mfa_code(user.mfa_secret_ciphertext, mfa_code):
        return None
    await create_admin_session(session, user)
    return user


async def revoke_admin_sessions(session: AsyncSession, user_id: UUID) -> int:
    now = datetime.now(UTC)
    records = (await session.scalars(
        select(AdminSession).where(AdminSession.user_id == user_id, AdminSession.revoked_at.is_(None))
    )).all()
    for record in records:
        record.revoked_at = now
    return len(records)
