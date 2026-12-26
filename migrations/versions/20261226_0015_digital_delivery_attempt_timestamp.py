"""track digital delivery attempts for safe manual reconciliation

Revision ID: 20261226_0015
Revises: 20261226_0014
Create Date: 2026-12-26
"""
from alembic import op
import sqlalchemy as sa

revision = "20261226_0015"
down_revision = "20261226_0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "digital_delivery_outbox",
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("digital_delivery_outbox", "last_attempt_at")
