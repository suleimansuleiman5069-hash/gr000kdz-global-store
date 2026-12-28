"""create GR000KdZ Admin Control Center security and approval schema

Revision ID: 20261228_0016
Revises: 20261226_0015
"""
from uuid import UUID as PyUUID

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261228_0016"
down_revision = "20261226_0015"
branch_labels = None
depends_on = None

ROLES = [
    (PyUUID("00000000-0000-4000-8000-000000000001"), "super_admin", "Super Admin", "Platform owner"),
    (PyUUID("00000000-0000-4000-8000-000000000002"), "operations_admin", "Operations Admin", "Daily operations"),
    (PyUUID("00000000-0000-4000-8000-000000000003"), "finance_admin", "Finance Admin", "Financial operations"),
    (PyUUID("00000000-0000-4000-8000-000000000004"), "critical_approver", "Critical Approver", "Independent critical approvals"),
]
PERMISSIONS = {
    "dashboard.read": "View platform dashboard and health",
    "users.read": "View customer accounts and analytics",
    "users.manage": "Manage customer account status",
    "team.read": "View administrative team",
    "team.invite": "Invite administrators",
    "team.manage": "Manage administrator access",
    "security.read": "View security events and audit history",
    "security.manage": "Manage security policies and sessions",
    "products.read": "View catalog products",
    "products.manage": "Manage products and categories",
    "suppliers.read": "View supplier registry",
    "suppliers.manage": "Manage supplier adapters and settings",
    "orders.read": "View orders and lifecycle",
    "orders.manage": "Perform permitted order operations",
    "payments.read": "View payment status and records",
    "payments.configure": "Configure payment adapters",
    "finance.read": "View ledger and reports",
    "finance.reconcile": "Run authorized reconciliation",
    "promos.read": "View campaigns and promo codes",
    "promos.manage": "Manage campaigns and promo codes",
    "referrals.read": "View referrals, agents and VIP",
    "referrals.manage": "Manage referrals and loyalty",
    "system.read": "View system health and settings",
    "system.configure": "Manage validated system configuration",
    "approvals.read": "View approval requests",
    "approvals.decide": "Approve or reject assigned requests",
    "approvals.execute": "Execute approved administrative actions",
}
ROLE_PERMISSIONS = {
    "super_admin": tuple(PERMISSIONS),
    "operations_admin": ("dashboard.read", "users.read", "team.read", "products.read", "products.manage", "suppliers.read", "suppliers.manage", "orders.read", "orders.manage", "promos.read", "promos.manage", "referrals.read", "referrals.manage", "system.read", "approvals.read"),
    "finance_admin": ("dashboard.read", "users.read", "team.read", "orders.read", "payments.read", "finance.read", "finance.reconcile", "promos.read", "referrals.read", "approvals.read", "approvals.decide"),
    "critical_approver": ("dashboard.read", "approvals.read", "approvals.decide", "security.read"),
}


def upgrade() -> None:
    op.create_table("admin_roles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("code", sa.String(48), nullable=False, unique=True),
        sa.Column("name", sa.String(96), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()))
    op.create_table("admin_permissions",
        sa.Column("code", sa.String(96), primary_key=True),
        sa.Column("description", sa.Text(), nullable=False))
    op.create_table("admin_role_permissions",
        sa.Column("role_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_roles.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("permission_code", sa.String(96), sa.ForeignKey("admin_permissions.code", ondelete="CASCADE"), primary_key=True))
    op.create_index("ix_admin_role_permissions_permission", "admin_role_permissions", ["permission_code"])
    op.create_table("admin_users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("telegram_user_id", sa.BigInteger(), nullable=False, unique=True),
        sa.Column("display_name", sa.String(128)),
        sa.Column("password_hash", sa.String(255)),
        sa.Column("mfa_secret_ciphertext", sa.Text()),
        sa.Column("mfa_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(16), nullable=False, server_default="invited"),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="RESTRICT")),
        sa.Column("last_login_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('invited','active','suspended','revoked')", name="admin_users_status_ck"))
    op.create_index("ix_admin_users_status_created", "admin_users", ["status", "created_at"])
    op.create_table("admin_user_roles",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("role_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_roles.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("granted_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()))
    op.create_table("admin_user_permission_overrides",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("permission_code", sa.String(96), sa.ForeignKey("admin_permissions.code", ondelete="CASCADE"), primary_key=True),
        sa.Column("effect", sa.String(8), nullable=False),
        sa.Column("granted_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("effect IN ('allow','deny')", name="admin_permission_override_effect_ck"))
    op.create_table("admin_user_attributes",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("attributes", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()))
    op.create_table("admin_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("revoked_at", sa.DateTime(timezone=True)))
    op.create_index("ix_admin_sessions_user_expiry", "admin_sessions", ["user_id", "expires_at"])
    op.create_table("admin_invitations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("telegram_user_id", sa.BigInteger(), nullable=False),
        sa.Column("role_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_roles.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("invited_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('pending','accepted','revoked','expired')", name="admin_invitations_status_ck"))
    op.create_index("ix_admin_invitations_telegram_status", "admin_invitations", ["telegram_user_id", "status"])
    op.create_table("admin_approval_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("action_code", sa.String(96), nullable=False),
        sa.Column("resource_type", sa.String(96), nullable=False),
        sa.Column("resource_id", sa.String(128)),
        sa.Column("payload", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("requested_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("required_approvals", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("executed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('pending','approved','rejected','expired','cancelled','executed','failed')", name="admin_approval_status_ck"),
        sa.CheckConstraint("required_approvals >= 2", name="admin_approval_min_two_ck"))
    op.create_index("ix_admin_approval_status_expiry", "admin_approval_requests", ["status", "expires_at"])
    op.create_table("admin_approval_votes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_approval_requests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("approver_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("decision", sa.String(8), nullable=False),
        sa.Column("reason", sa.String(1000)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("request_id", "approver_id", name="uq_admin_approval_one_vote_per_admin"),
        sa.CheckConstraint("decision IN ('approve','reject')", name="admin_approval_vote_decision_ck"))
    op.create_index("ix_admin_approval_votes_approver", "admin_approval_votes", ["approver_id", "created_at"])
    op.create_table("admin_telegram_updates",
        sa.Column("update_id", sa.BigInteger(), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="processing"),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("processed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('processing','processed')", name="admin_telegram_updates_status_ck"))
    op.create_index("ix_admin_telegram_updates_lease", "admin_telegram_updates", ["status", "lease_until"])
    op.create_table("admin_auth_attempts",
        sa.Column("telegram_user_id", sa.BigInteger(), primary_key=True),
        sa.Column("failed_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("locked_until", sa.DateTime(timezone=True)),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()))
    op.create_table("admin_audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="RESTRICT")),
        sa.Column("action_code", sa.String(96), nullable=False),
        sa.Column("resource_type", sa.String(96), nullable=False),
        sa.Column("resource_id", sa.String(128)),
        sa.Column("event_metadata", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()))
    op.create_index("ix_admin_audit_resource_created", "admin_audit_logs", ["resource_type", "resource_id", "created_at"])
    op.execute("""
      CREATE FUNCTION reject_admin_audit_mutation() RETURNS trigger LANGUAGE plpgsql AS $admin$
      BEGIN RAISE EXCEPTION 'admin_audit_logs is append-only'; END; $admin$;
    """)
    op.execute("""
      CREATE TRIGGER admin_audit_logs_immutable BEFORE UPDATE OR DELETE ON admin_audit_logs
      FOR EACH ROW EXECUTE FUNCTION reject_admin_audit_mutation();
    """)
    op.execute("""
      CREATE FUNCTION reject_admin_approval_payload_mutation() RETURNS trigger LANGUAGE plpgsql AS $approval$
      BEGIN RAISE EXCEPTION 'admin_approval_requests payload is immutable'; END; $approval$;
    """)
    op.execute("""
      CREATE TRIGGER admin_approval_payload_immutable
      BEFORE UPDATE OF action_code, resource_type, resource_id, payload, payload_hash, requested_by, required_approvals
      ON admin_approval_requests
      FOR EACH ROW EXECUTE FUNCTION reject_admin_approval_payload_mutation();
    """)

    op.execute("""
      DO $admin$
      DECLARE
        table_name text;
        db_role text;
      BEGIN
        FOREACH table_name IN ARRAY ARRAY[
          'admin_roles', 'admin_permissions', 'admin_role_permissions',
          'admin_users', 'admin_user_roles', 'admin_user_permission_overrides', 'admin_user_attributes',
          'admin_sessions', 'admin_invitations', 'admin_approval_requests',
          'admin_approval_votes', 'admin_audit_logs', 'admin_auth_attempts', 'admin_telegram_updates'
        ] LOOP
          EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', table_name);
          EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC', table_name);
          FOREACH db_role IN ARRAY ARRAY['anon', 'authenticated', 'service_role', 'gr000kdz_app'] LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = db_role) THEN
              EXECUTE format('REVOKE ALL ON TABLE public.%I FROM %I', table_name, db_role);
            END IF;
          END LOOP;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
            EXECUTE format(
              'CREATE POLICY admin_app_access ON public.%I FOR ALL TO gr000kdz_app USING (true) WITH CHECK (true)',
              table_name
            );
          END IF;
        END LOOP;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
          GRANT SELECT ON admin_roles, admin_permissions, admin_role_permissions TO gr000kdz_app;
          GRANT SELECT, INSERT, UPDATE ON admin_users TO gr000kdz_app;
          GRANT SELECT, INSERT, DELETE ON admin_user_roles, admin_user_permission_overrides TO gr000kdz_app;
          GRANT SELECT, INSERT, UPDATE ON admin_user_attributes TO gr000kdz_app;
          GRANT SELECT, INSERT, UPDATE ON admin_sessions, admin_invitations, admin_approval_requests TO gr000kdz_app;
          GRANT SELECT, INSERT ON admin_approval_votes, admin_audit_logs TO gr000kdz_app;
          GRANT SELECT, INSERT, UPDATE, DELETE ON admin_auth_attempts TO gr000kdz_app;
          GRANT SELECT, INSERT, UPDATE ON admin_telegram_updates TO gr000kdz_app;
        END IF;
      END;
      $admin$;
    """)
    roles = sa.table("admin_roles", sa.column("id", postgresql.UUID(as_uuid=True)), sa.column("code", sa.String()), sa.column("name", sa.String()), sa.column("description", sa.Text()))
    op.bulk_insert(roles, [{"id": rid, "code": code, "name": name, "description": description} for rid, code, name, description in ROLES])
    permissions = sa.table("admin_permissions", sa.column("code", sa.String()), sa.column("description", sa.Text()))
    op.bulk_insert(permissions, [{"code": code, "description": description} for code, description in PERMISSIONS.items()])
    role_ids = {code: rid for rid, code, _name, _description in ROLES}
    role_permissions = sa.table("admin_role_permissions", sa.column("role_id", postgresql.UUID(as_uuid=True)), sa.column("permission_code", sa.String()))
    op.bulk_insert(role_permissions, [{"role_id": role_ids[role], "permission_code": permission} for role, codes in ROLE_PERMISSIONS.items() for permission in codes])


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS admin_audit_logs_immutable ON admin_audit_logs")
    op.execute("DROP TRIGGER IF EXISTS admin_approval_payload_immutable ON admin_approval_requests")
    op.execute("DROP FUNCTION IF EXISTS reject_admin_approval_payload_mutation()")
    op.execute("DROP FUNCTION IF EXISTS reject_admin_audit_mutation()")
    for table in ("admin_audit_logs", "admin_telegram_updates", "admin_auth_attempts", "admin_approval_votes", "admin_approval_requests", "admin_invitations", "admin_sessions", "admin_user_attributes", "admin_user_permission_overrides", "admin_user_roles", "admin_users", "admin_role_permissions", "admin_permissions", "admin_roles"):
        op.drop_table(table)
