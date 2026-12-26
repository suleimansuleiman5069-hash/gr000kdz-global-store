"""allow reviewed retries for monthly loyalty notices

Revision ID: 20261226_0013
Revises: 20261226_0012
Create Date: 2026-12-26
"""
from alembic import op
import sqlalchemy as sa

revision = "20261226_0013"
down_revision = "20261226_0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(
        "loyalty_notice_status_ck",
        "loyalty_monthly_notices",
        type_="check",
    )
    op.create_check_constraint(
        "loyalty_notice_status_ck",
        "loyalty_monthly_notices",
        "status IN ('sending','sent','failed','retry_pending')",
    )


def downgrade() -> None:
    op.execute(
        "UPDATE loyalty_monthly_notices SET status='failed' "
        "WHERE status='retry_pending'"
    )
    op.drop_constraint(
        "loyalty_notice_status_ck",
        "loyalty_monthly_notices",
        type_="check",
    )
    op.create_check_constraint(
        "loyalty_notice_status_ck",
        "loyalty_monthly_notices",
        "status IN ('sending','sent','failed')",
    )
