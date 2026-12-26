"""add immutable chart of accounts

Revision ID: 20261226_0003
Revises: 20261226_0002
Create Date: 2026-12-26
"""

import sqlalchemy as sa
from alembic import op

revision = "20261226_0003"
down_revision = "20261226_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ledger_accounts",
        sa.Column("account_code", sa.String(64), primary_key=True),
        sa.Column("account_name", sa.String(128), nullable=False),
        sa.Column("account_type", sa.String(16), nullable=False),
        sa.Column("normal_balance", sa.String(6), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "account_code ~ '^[A-Za-z0-9][A-Za-z0-9:_-]{1,63}$'",
            name="ledger_accounts_code_format_ck",
        ),
        sa.CheckConstraint(
            "length(btrim(account_name)) BETWEEN 2 AND 128",
            name="ledger_accounts_name_length_ck",
        ),
        sa.CheckConstraint(
            "account_type IN ('asset', 'liability', 'equity', 'revenue', 'expense')",
            name="ledger_accounts_type_ck",
        ),
        sa.CheckConstraint(
            "normal_balance IN ('debit', 'credit')",
            name="ledger_accounts_normal_balance_ck",
        ),
    )
    op.create_index("ix_ledger_accounts_account_type", "ledger_accounts", ["account_type"])
    op.create_foreign_key(
        "ledger_entries_account_code_fkey",
        "ledger_entries",
        "ledger_accounts",
        ["account_code"],
        ["account_code"],
    )

    op.execute("ALTER TABLE public.ledger_accounts ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.ledger_accounts FROM PUBLIC")
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_accounts FROM anon';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_accounts FROM authenticated';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE 'GRANT SELECT, INSERT ON TABLE public.ledger_accounts TO service_role';
          END IF;
        END $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.reject_ledger_account_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
          RAISE EXCEPTION
            'chart-of-accounts records are immutable; create a new account code instead'
            USING ERRCODE = '55000';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_accounts_immutable_trg
        BEFORE UPDATE OR DELETE ON public.ledger_accounts
        FOR EACH ROW
        EXECUTE FUNCTION public.reject_ledger_account_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_accounts_no_truncate_trg
        BEFORE TRUNCATE ON public.ledger_accounts
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_ledger_account_mutation();
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_accounts_no_truncate_trg ON public.ledger_accounts"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_accounts_immutable_trg ON public.ledger_accounts"
    )
    op.execute("DROP FUNCTION IF EXISTS public.reject_ledger_account_mutation()")
    op.drop_constraint(
        "ledger_entries_account_code_fkey", "ledger_entries", type_="foreignkey"
    )
    op.drop_index("ix_ledger_accounts_account_type", table_name="ledger_accounts")
    op.drop_table("ledger_accounts")
