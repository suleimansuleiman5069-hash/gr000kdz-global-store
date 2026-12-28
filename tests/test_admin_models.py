from app.modules.admin.models import (
    AdminApprovalRequest,
    AdminApprovalVote,
    AdminAuditLog,
    AdminAuthAttempt,
    AdminInvitation,
    AdminPermission,
    AdminRole,
    AdminRolePermission,
    AdminSession,
    AdminTelegramUpdate,
    AdminUser,
    AdminUserAttributes,
    AdminUserPermissionOverride,
    AdminUserRole,
)


def test_admin_control_center_tables_are_registered():
    expected = {
        "admin_roles", "admin_permissions", "admin_role_permissions", "admin_users",
        "admin_user_roles", "admin_user_permission_overrides", "admin_user_attributes",
        "admin_sessions", "admin_invitations", "admin_approval_requests",
        "admin_approval_votes", "admin_audit_logs", "admin_auth_attempts",
        "admin_telegram_updates",
    }
    actual = {
        model.__tablename__
        for model in (
            AdminRole, AdminPermission, AdminRolePermission, AdminUser, AdminUserRole,
            AdminUserPermissionOverride, AdminUserAttributes, AdminSession,
            AdminInvitation, AdminApprovalRequest, AdminApprovalVote, AdminAuditLog,
            AdminAuthAttempt, AdminTelegramUpdate,
        )
    }
    assert actual == expected


def test_admin_approval_requires_two_independent_approvals():
    assert "admin_approval_min_two_ck" in {c.name for c in AdminApprovalRequest.__table__.constraints}
    assert "uq_admin_approval_one_vote_per_admin" in {c.name for c in AdminApprovalVote.__table__.constraints}


def test_admin_audit_log_is_append_only_by_schema_contract():
    columns = set(AdminAuditLog.__table__.columns.keys())
    assert {"created_at", "event_metadata"}.issubset(columns)
    assert "updated_at" not in columns
