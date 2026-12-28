"""Add auditable customer account suspension controls.

Revision ID: 20261228_0028
Revises: 20261228_0027
"""
# ruff: noqa: I001
import sqlalchemy as sa

from alembic import op

revision = "20261228_0028"
down_revision = "20261228_0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "telegram_users",
        sa.Column("account_status", sa.String(length=16), nullable=False, server_default="active"),
        schema="public",
    )
    op.add_column(
        "telegram_users",
        sa.Column("suspended_at", sa.DateTime(timezone=True), nullable=True),
        schema="public",
    )
    op.add_column(
        "telegram_users",
        sa.Column("suspended_by_admin_id", sa.Uuid(), nullable=True),
        schema="public",
    )
    op.add_column(
        "telegram_users",
        sa.Column("suspension_reason", sa.String(length=500), nullable=True),
        schema="public",
    )
    op.create_foreign_key(
        "fk_telegram_users_suspended_by_admin",
        "telegram_users",
        "admin_users",
        ["suspended_by_admin_id"],
        ["id"],
        source_schema="public",
        referent_schema="public",
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "telegram_users_account_status_ck",
        "telegram_users",
        "account_status IN ('active','suspended')",
        schema="public",
    )
    op.create_check_constraint(
        "telegram_users_suspension_state_ck",
        "telegram_users",
        """(
          account_status = 'active'
          AND suspended_at IS NULL
          AND suspended_by_admin_id IS NULL
          AND suspension_reason IS NULL
        ) OR (
          account_status = 'suspended'
          AND suspended_at IS NOT NULL
          AND suspended_by_admin_id IS NOT NULL
          AND suspension_reason IS NOT NULL
          AND length(trim(suspension_reason)) BETWEEN 3 AND 500
        )""",
        schema="public",
    )
    op.create_index(
        "ix_telegram_users_account_status_created",
        "telegram_users",
        ["account_status", "created_at"],
        schema="public",
    )


def downgrade() -> None:
    op.drop_index("ix_telegram_users_account_status_created", table_name="telegram_users", schema="public")
    op.drop_constraint("telegram_users_suspension_state_ck", "telegram_users", schema="public", type_="check")
    op.drop_constraint("telegram_users_account_status_ck", "telegram_users", schema="public", type_="check")
    op.drop_constraint("fk_telegram_users_suspended_by_admin", "telegram_users", schema="public", type_="foreignkey")
    op.drop_column("telegram_users", "suspension_reason", schema="public")
    op.drop_column("telegram_users", "suspended_by_admin_id", schema="public")
    op.drop_column("telegram_users", "suspended_at", schema="public")
    op.drop_column("telegram_users", "account_status", schema="public")
