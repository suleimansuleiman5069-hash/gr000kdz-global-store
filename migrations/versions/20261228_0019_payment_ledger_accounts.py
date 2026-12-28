"""seed payment clearing and revenue ledger accounts

Revision ID: 20261228_0019
Revises: 20261228_0018
"""
import sqlalchemy as sa
from alembic import op

revision = "20261228_0019"
down_revision = "20261228_0018"
branch_labels = None
depends_on = None

ACCOUNTS = [
    ("ASSET:PAYMENT_CLEARING:NOWPAYMENTS", "NOWPayments Payment Clearing", "asset", "debit"),
    ("LIABILITY:ORDERS:UNFULFILLED", "Customer Funds - Unfulfilled Orders", "liability", "credit"),
    ("REVENUE:SALES", "Sales Revenue", "revenue", "credit"),
]


def upgrade() -> None:
    connection = op.get_bind()
    for account_code, account_name, account_type, normal_balance in ACCOUNTS:
        existing = connection.execute(
            sa.text("SELECT account_name, account_type, normal_balance FROM ledger_accounts WHERE account_code = :code"),
            {"code": account_code},
        ).mappings().first()
        if existing:
            if (
                existing["account_name"] != account_name
                or existing["account_type"] != account_type
                or existing["normal_balance"] != normal_balance
            ):
                raise RuntimeError(f"Ledger account {account_code} exists with incompatible definition")
            continue
        connection.execute(
            sa.text("""
                INSERT INTO ledger_accounts (account_code, account_name, account_type, normal_balance)
                VALUES (:code, :name, :type, :balance)
            """),
            {"code": account_code, "name": account_name, "type": account_type, "balance": normal_balance},
        )


def downgrade() -> None:
    connection = op.get_bind()
    for account_code, _account_name, _account_type, _normal_balance in ACCOUNTS:
        used = connection.execute(
            sa.text("SELECT EXISTS (SELECT 1 FROM ledger_entries WHERE account_code = :code)"),
            {"code": account_code},
        ).scalar()
        if used:
            raise RuntimeError(f"Cannot remove used ledger account {account_code}")
        connection.execute(
            sa.text("DELETE FROM ledger_accounts WHERE account_code = :code"),
            {"code": account_code},
        )
