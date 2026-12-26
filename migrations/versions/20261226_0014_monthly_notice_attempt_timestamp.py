"""track monthly loyalty notice delivery attempts

Revision ID: 20261226_0014
Revises: 20261226_0013
Create Date: 2026-12-26
"""
from alembic import op
import sqlalchemy as sa

revision = "20261226_0014"
down_revision = "20261226_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "loyalty_monthly_notices",
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("loyalty_monthly_notices", "last_attempt_at")
