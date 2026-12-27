"""index loyalty ledger by cycle month and Telegram identity

Revision ID: 20261226_0012
Revises: 20261226_0011
Create Date: 2026-12-26
"""
from alembic import op

revision = "20261226_0012"
down_revision = "20261226_0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_loyalty_entries_cycle_month_telegram_id",
        "loyalty_ledger_entries",
        ["cycle_month", "telegram_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_loyalty_entries_cycle_month_telegram_id",
        table_name="loyalty_ledger_entries",
    )
