"""Authentication and authorization primitives for GR000KdZ administrators."""
# ruff: noqa: I001
from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken
import pyotp
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.modules.admin.models import (
    AdminAuthAttempt,
    AdminAuditLog,
    AdminUserAttributes,
    AdminInvitation,
    AdminPermission,
    AdminRole,
    AdminRolePermission,
    AdminSession,
    AdminUser,
    AdminUserPermissionOverride,
    AdminUserRole,
)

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


def evaluate_abac_attributes(
    attributes: dict,
    *,
    user_id: UUID,
    permission_code: str,
    context: dict | None = None,
) -> bool:
    if not context:
        return True
    if permission_code == "approvals.decide" and (
        context.get("requester_id") is None or str(context.get("requester_id")) == str(user_id)
    ):
        return False
    allowed_environments = attributes.get("allowed_environments") or []
    environment = context.get("environment")
    if allowed_environments and environment not in allowed_environments:
        return False
    allowed_countries = attributes.get("allowed_countries") or []
    country = context.get("country")
    if allowed_countries and (not country or country.upper() not in allowed_countries):
        return False
    allowed_resources = attributes.get("allowed_resource_types") or []
    resource_type = context.get("resource_type")
    if allowed_resources and resource_type not in allowed_resources:
        return False
    max_amount = attributes.get("max_approval_amount_minor")
    amount = context.get("amount_minor")
    if max_amount is not None and (amount is None or int(amount) > int(max_amount)):
        return False
    return True


async def has_admin_permission(
    session: AsyncSession,
    user_id: UUID,
    permission_code: str,
    *,
    context: dict | None = None,
) -> bool:
    override = await session.scalar(
        select(AdminUserPermissionOverride.effect).where(
            AdminUserPermissionOverride.user_id == user_id,
            AdminUserPermissionOverride.permission_code == permission_code,
        )
    )
    if override == "deny":
        return False
    if override != "allow":
        statement = (
            select(AdminRolePermission.permission_code)
            .join(AdminUserRole, AdminUserRole.role_id == AdminRolePermission.role_id)
            .where(AdminUserRole.user_id == user_id, AdminRolePermission.permission_code == permission_code)
            .limit(1)
        )
        if await session.scalar(statement) is None:
            return False
    attributes_record = await session.get(AdminUserAttributes, user_id)
    attributes = attributes_record.attributes if attributes_record else {}
    return evaluate_abac_attributes(
        attributes or {},
        user_id=user_id,
        permission_code=permission_code,
        context=context,
    )


async def set_admin_attributes(
    session: AsyncSession,
    *,
    user_id: UUID,
    attributes: dict,
    updated_by: AdminUser,
) -> AdminUserAttributes:
    allowed_keys = {
        "allowed_environments",
        "allowed_countries",
        "allowed_resource_types",
        "max_approval_amount_minor",
    }
    if not isinstance(attributes, dict) or set(attributes) - allowed_keys:
        raise ValueError("Unsupported ABAC attribute.")
    for key in ("allowed_environments", "allowed_countries", "allowed_resource_types"):
        value = attributes.get(key, [])
        if not isinstance(value, list) or any(not isinstance(item, str) or not item for item in value):
            raise ValueError(f"{key} must be a list of non-empty strings.")
    environments = attributes.get("allowed_environments", [])
    if any(item not in {"development", "staging", "production"} for item in environments):
        raise ValueError("Invalid environment scope.")
    countries = [item.upper() for item in attributes.get("allowed_countries", [])]
    if any(len(item) != 2 or not item.isalpha() for item in countries):
        raise ValueError("Country scopes must be ISO alpha-2 codes.")
    attributes["allowed_countries"] = countries
    max_amount = attributes.get("max_approval_amount_minor")
    if max_amount is not None and (not isinstance(max_amount, int) or max_amount < 0):
        raise ValueError("Maximum approval amount must be non-negative minor units.")
    target = await session.get(AdminUser, user_id)
    if target is None:
        raise ValueError("Administrator was not found.")
    record = await session.get(AdminUserAttributes, user_id)
    if record is None:
        record = AdminUserAttributes(user_id=user_id, attributes=attributes, updated_by=updated_by.id)
        session.add(record)
    else:
        record.attributes = attributes
        record.updated_by = updated_by.id
    session.add(AdminAuditLog(
        actor_id=updated_by.id,
        action_code="admin.abac.attributes_updated",
        resource_type="admin_user",
        resource_id=str(user_id),
        event_metadata={"attribute_keys": sorted(attributes)},
    ))
    await session.flush()
    return record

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


LOGIN_WINDOW_MINUTES = 15
LOGIN_FAILURE_LIMIT = 5
LOGIN_LOCK_MINUTES = 15


async def login_is_locked(session: AsyncSession, telegram_user_id: int) -> bool:
    attempt = await session.get(AdminAuthAttempt, telegram_user_id)
    if attempt is None:
        return False
    now = datetime.now(UTC)
    if attempt.locked_until and attempt.locked_until > now:
        return True
    if now - attempt.window_started_at > timedelta(minutes=LOGIN_WINDOW_MINUTES):
        attempt.failed_attempts = 0
        attempt.window_started_at = now
        attempt.locked_until = None
    return False


async def record_failed_login(session: AsyncSession, telegram_user_id: int) -> None:
    now = datetime.now(UTC)
    attempt = await session.get(AdminAuthAttempt, telegram_user_id)
    if attempt is None:
        attempt = AdminAuthAttempt(telegram_user_id=telegram_user_id, failed_attempts=1, window_started_at=now)
        session.add(attempt)
        return
    if now - attempt.window_started_at > timedelta(minutes=LOGIN_WINDOW_MINUTES):
        attempt.failed_attempts = 0
        attempt.window_started_at = now
        attempt.locked_until = None
    attempt.failed_attempts += 1
    if attempt.failed_attempts >= LOGIN_FAILURE_LIMIT:
        attempt.locked_until = now + timedelta(minutes=LOGIN_LOCK_MINUTES)


async def clear_login_failures(session: AsyncSession, telegram_user_id: int) -> None:
    attempt = await session.get(AdminAuthAttempt, telegram_user_id)
    if attempt is not None:
        await session.delete(attempt)


async def bootstrap_super_admin(
    session: AsyncSession, *, telegram_user_id: int, bootstrap_token: str, password: str
) -> tuple[AdminUser, str]:
    expected = settings.admin_bootstrap_token
    if not expected or not secrets.compare_digest(bootstrap_token, expected):
        raise ValueError("Invalid bootstrap authorization")
    existing = await session.scalar(
        select(AdminUser.id)
        .join(AdminUserRole, AdminUserRole.user_id == AdminUser.id)
        .join(AdminRole, AdminRole.id == AdminUserRole.role_id)
        .where(AdminRole.code == "super_admin")
        .limit(1)
    )
    if existing is not None:
        raise ValueError("Super Admin bootstrap has already been completed")
    if await session.scalar(select(AdminUser.id).where(AdminUser.telegram_user_id == telegram_user_id)):
        raise ValueError("This Telegram identity is already registered")
    role = await session.scalar(select(AdminRole).where(AdminRole.code == "super_admin"))
    if role is None:
        raise RuntimeError("Admin role registry is not initialized")
    secret = pyotp.random_base32()
    user = AdminUser(
        telegram_user_id=telegram_user_id,
        password_hash=hash_admin_password(password),
        mfa_secret_ciphertext=encrypt_mfa_secret(secret),
        mfa_enabled=False,
        status="invited",
    )
    session.add(user)
    await session.flush()
    session.add(AdminUserRole(user_id=user.id, role_id=role.id, granted_by=user.id))
    session.add(AdminAuditLog(
        actor_id=user.id,
        action_code="admin.bootstrap.created",
        resource_type="admin_user",
        resource_id=str(user.id),
        event_metadata={"telegram_user_id": telegram_user_id},
    ))
    return user, secret


async def create_admin_invitation(
    session: AsyncSession, *, telegram_user_id: int, role_code: str, invited_by: AdminUser
) -> str:
    if role_code not in {"operations_admin", "finance_admin", "critical_approver"}:
        raise ValueError("This role cannot be assigned through a standard invitation")
    role = await session.scalar(select(AdminRole).where(AdminRole.code == role_code))
    if role is None:
        raise RuntimeError("Admin role registry is not initialized")
    existing = await session.scalar(select(AdminUser.id).where(AdminUser.telegram_user_id == telegram_user_id))
    if existing is not None:
        raise ValueError("This Telegram identity already has an administrator account")
    raw_token = secrets.token_urlsafe(32)
    session.add(AdminInvitation(
        telegram_user_id=telegram_user_id,
        role_id=role.id,
        token_hash=hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
        invited_by=invited_by.id,
        expires_at=datetime.now(UTC) + timedelta(hours=24),
    ))
    session.add(AdminAuditLog(
        actor_id=invited_by.id,
        action_code="admin.invitation.created",
        resource_type="admin_invitation",
        resource_id=str(telegram_user_id),
        event_metadata={"role": role_code},
    ))
    return raw_token


async def accept_admin_invitation(
    session: AsyncSession, *, telegram_user_id: int, invitation_token: str, password: str
) -> tuple[AdminUser, str]:
    token_hash = hashlib.sha256(invitation_token.encode("utf-8")).hexdigest()
    invitation = await session.scalar(
        select(AdminInvitation).where(
            AdminInvitation.token_hash == token_hash,
            AdminInvitation.telegram_user_id == telegram_user_id,
            AdminInvitation.status == "pending",
            AdminInvitation.expires_at > datetime.now(UTC),
        )
    )
    if invitation is None:
        raise ValueError("Invitation is invalid or expired")
    if await session.scalar(select(AdminUser.id).where(AdminUser.telegram_user_id == telegram_user_id)):
        raise ValueError("This Telegram identity already has an administrator account")
    secret = pyotp.random_base32()
    user = AdminUser(
        telegram_user_id=telegram_user_id,
        password_hash=hash_admin_password(password),
        mfa_secret_ciphertext=encrypt_mfa_secret(secret),
        mfa_enabled=False,
        status="invited",
        created_by=invitation.invited_by,
    )
    session.add(user)
    await session.flush()
    session.add(AdminUserRole(user_id=user.id, role_id=invitation.role_id, granted_by=invitation.invited_by))
    invitation.status = "accepted"
    invitation.accepted_at = datetime.now(UTC)
    session.add(AdminAuditLog(
        actor_id=invitation.invited_by,
        action_code="admin.invitation.accepted",
        resource_type="admin_user",
        resource_id=str(user.id),
        event_metadata={"telegram_user_id": telegram_user_id},
    ))
    return user, secret


async def activate_admin_after_mfa(
    session: AsyncSession, *, telegram_user_id: int, code: str
) -> bool:
    user = await session.scalar(
        select(AdminUser).where(AdminUser.telegram_user_id == telegram_user_id, AdminUser.status == "invited")
    )
    if user is None or not user.mfa_secret_ciphertext:
        return False
    if not verify_mfa_code(user.mfa_secret_ciphertext, code):
        return False
    user.mfa_enabled = True
    user.status = "active"
    session.add(AdminAuditLog(
        actor_id=user.id,
        action_code="admin.mfa.activated",
        resource_type="admin_user",
        resource_id=str(user.id),
        event_metadata={},
    ))
    return True



async def set_admin_permission_override(
    session: AsyncSession,
    *,
    user_id: UUID,
    permission_code: str,
    effect: str,
    updated_by: AdminUser,
) -> AdminUserPermissionOverride:
    if effect not in {"allow", "deny"}:
        raise ValueError("Permission effect must be allow or deny.")
    target = await session.get(AdminUser, user_id)
    if target is None:
        raise ValueError("Administrator was not found.")
    permission = await session.get(AdminPermission, permission_code)
    if permission is None:
        raise ValueError("Permission code was not found.")
    is_super_admin = await session.scalar(
        select(AdminUserRole.user_id)
        .join(AdminRole, AdminRole.id == AdminUserRole.role_id)
        .where(AdminUserRole.user_id == user_id, AdminRole.code == "super_admin")
        .limit(1)
    )
    if is_super_admin:
        raise ValueError("Super Admin permissions cannot be overridden.")
    protected_permissions = {
        "team.manage", "security.manage", "approvals.execute",
        "payments.configure", "finance.reconcile",
    }
    if effect == "allow" and permission_code in protected_permissions:
        raise ValueError("This permission requires a separate critical approval workflow.")
    record = await session.get(AdminUserPermissionOverride, (user_id, permission_code))
    if record is None:
        record = AdminUserPermissionOverride(
            user_id=user_id,
            permission_code=permission_code,
            effect=effect,
            granted_by=updated_by.id,
        )
        session.add(record)
    else:
        record.effect = effect
        record.granted_by = updated_by.id
    session.add(AdminAuditLog(
        actor_id=updated_by.id,
        action_code="admin.permission.override_updated",
        resource_type="admin_user",
        resource_id=str(user_id),
        event_metadata={"permission_code": permission_code, "effect": effect},
    ))
    await session.flush()
    return record
