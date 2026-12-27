"""index ledger account foreign key

Revision ID: 20261226_0010
Revises: 20261226_0009
Create Date: 2026-12-26
"""
from alembic import op

revision = "20261226_0010"
down_revision = "20261226_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_ledger_entries_account_code", "ledger_entries", ["account_code"])


def downgrade() -> None:
    op.drop_index("ix_ledger_entries_account_code", table_name="ledger_entries")
