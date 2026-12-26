"""enforce balanced and immutable ledger postings

Revision ID: 20261226_0002
Revises: 20261224_0001
Create Date: 2026-12-26
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261226_0002"
down_revision = "20261224_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ledger_transactions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("idempotency_key", sa.String(80), nullable=False, unique=True),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("description", sa.String(255)),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("total_minor", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("total_minor > 0", name="ledger_transactions_positive_total_ck"),
        sa.CheckConstraint(
            "currency ~ '^[A-Z]{3}
    )
    op.create_index(
        "ix_ledger_transactions_created_at",
        "ledger_transactions",
        ["created_at"],
    )
    op.execute("ALTER TABLE public.ledger_transactions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.ledger_entries ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM PUBLIC")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.ledger_entries FROM PUBLIC")
    op.execute(
        """
        DO $
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM anon';
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_entries FROM anon';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM authenticated';
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_entries FROM authenticated';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE 'GRANT SELECT, INSERT ON TABLE public.ledger_transactions TO service_role';
            EXECUTE 'GRANT SELECT, INSERT ON TABLE public.ledger_entries TO service_role';
          END IF;
        END $;
        """
    )
    op.create_foreign_key(
        "ledger_entries_transaction_id_fkey",
        "ledger_entries",
        "ledger_transactions",
        ["transaction_id"],
        ["id"],
    )
    op.create_check_constraint(
        "ledger_posting_positive_one_sided_ck",
        "ledger_entries",
        "(debit_minor > 0 AND credit_minor = 0) OR (credit_minor > 0 AND debit_minor = 0)",
    )
    op.create_check_constraint(
        "ledger_posting_account_code_ck",
        "ledger_entries",
        "account_code ~ '^[A-Za-z0-9][A-Za-z0-9:_-]{1,63}
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.assert_ledger_transaction_balanced()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_transaction_id uuid;
          v_header_currency varchar(3);
          v_header_total bigint;
          v_line_count bigint;
          v_debit numeric;
          v_credit numeric;
          v_currency_count bigint;
          v_entry_currency varchar(3);
        BEGIN
          IF TG_TABLE_NAME = 'ledger_transactions' THEN
            v_transaction_id := NEW.id;
          ELSE
            v_transaction_id := NEW.transaction_id;
          END IF;

          SELECT currency, total_minor
            INTO v_header_currency, v_header_total
            FROM public.ledger_transactions
           WHERE id = v_transaction_id;

          IF NOT FOUND THEN
            RAISE EXCEPTION 'ledger transaction header % is missing', v_transaction_id
              USING ERRCODE = '23503';
          END IF;

          SELECT count(*),
                 COALESCE(sum(debit_minor), 0),
                 COALESCE(sum(credit_minor), 0),
                 count(DISTINCT currency),
                 min(currency)
            INTO v_line_count, v_debit, v_credit, v_currency_count, v_entry_currency
            FROM public.ledger_entries
           WHERE transaction_id = v_transaction_id;

          IF v_line_count < 2
             OR v_debit <= 0
             OR v_debit <> v_credit
             OR v_debit <> v_header_total
             OR v_currency_count <> 1
             OR v_entry_currency <> v_header_currency THEN
            RAISE EXCEPTION
              'ledger transaction % does not match its balanced header',
              v_transaction_id
              USING ERRCODE = '23514';
          END IF;
          RETURN NULL;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER ledger_transactions_balanced_header_ct
        AFTER INSERT ON public.ledger_transactions
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION public.assert_ledger_transaction_balanced();
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER ledger_entries_balanced_transaction_ct
        AFTER INSERT ON public.ledger_entries
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION public.assert_ledger_transaction_balanced();
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.reject_ledger_entry_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
          RAISE EXCEPTION
            'posted ledger transactions and entries are immutable; post a reversing transaction instead'
            USING ERRCODE = '55000';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_entries_immutable_trg
        BEFORE UPDATE OR DELETE ON public.ledger_entries
        FOR EACH ROW
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_transactions_immutable_trg
        BEFORE UPDATE OR DELETE ON public.ledger_transactions
        FOR EACH ROW
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_entries_no_truncate_trg
        BEFORE TRUNCATE ON public.ledger_entries
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_transactions_no_truncate_trg
        BEFORE TRUNCATE ON public.ledger_transactions
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_no_truncate_trg ON public.ledger_transactions"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_no_truncate_trg ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_immutable_trg ON public.ledger_transactions"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_immutable_trg ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_balanced_transaction_ct ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_balanced_header_ct ON public.ledger_transactions"
    )
    op.execute("DROP FUNCTION IF EXISTS public.reject_ledger_entry_mutation()")
    op.execute("DROP FUNCTION IF EXISTS public.assert_ledger_transaction_balanced()")
    op.drop_constraint(
        "ledger_posting_account_code_ck", "ledger_entries", type_="check"
    )
    op.drop_constraint(
        "ledger_posting_positive_one_sided_ck", "ledger_entries", type_="check"
    )
    op.drop_constraint(
        "ledger_entries_transaction_id_fkey", "ledger_entries", type_="foreignkey"
    )
    op.drop_index("ix_ledger_transactions_created_at", table_name="ledger_transactions")
    op.drop_table("ledger_transactions")
",
            name="ledger_transactions_currency_format_ck",
        ),
        sa.CheckConstraint(
            "idempotency_key ~ '^ledger:[0-9a-f]{64}
    )
    op.create_index(
        "ix_ledger_transactions_created_at",
        "ledger_transactions",
        ["created_at"],
    )
    op.execute("ALTER TABLE public.ledger_transactions ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM PUBLIC")
    op.execute(
        """
        DO $
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM anon';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM authenticated';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE 'GRANT SELECT, INSERT ON TABLE public.ledger_transactions TO service_role';
          END IF;
        END $;
        """
    )
    op.create_foreign_key(
        "ledger_entries_transaction_id_fkey",
        "ledger_entries",
        "ledger_transactions",
        ["transaction_id"],
        ["id"],
    )
    op.create_check_constraint(
        "ledger_posting_positive_one_sided_ck",
        "ledger_entries",
        "(debit_minor > 0 AND credit_minor = 0) OR (credit_minor > 0 AND debit_minor = 0)",
    )
    op.create_check_constraint(
        "ledger_posting_account_code_ck",
        "ledger_entries",
        "length(btrim(account_code)) >= 2",
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.assert_ledger_transaction_balanced()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_transaction_id uuid;
          v_header_currency varchar(3);
          v_header_total bigint;
          v_line_count bigint;
          v_debit numeric;
          v_credit numeric;
          v_currency_count bigint;
          v_entry_currency varchar(3);
        BEGIN
          IF TG_TABLE_NAME = 'ledger_transactions' THEN
            v_transaction_id := NEW.id;
          ELSE
            v_transaction_id := NEW.transaction_id;
          END IF;

          SELECT currency, total_minor
            INTO v_header_currency, v_header_total
            FROM public.ledger_transactions
           WHERE id = v_transaction_id;

          IF NOT FOUND THEN
            RAISE EXCEPTION 'ledger transaction header % is missing', v_transaction_id
              USING ERRCODE = '23503';
          END IF;

          SELECT count(*),
                 COALESCE(sum(debit_minor), 0),
                 COALESCE(sum(credit_minor), 0),
                 count(DISTINCT currency),
                 min(currency)
            INTO v_line_count, v_debit, v_credit, v_currency_count, v_entry_currency
            FROM public.ledger_entries
           WHERE transaction_id = v_transaction_id;

          IF v_line_count < 2
             OR v_debit <= 0
             OR v_debit <> v_credit
             OR v_debit <> v_header_total
             OR v_currency_count <> 1
             OR v_entry_currency <> v_header_currency THEN
            RAISE EXCEPTION
              'ledger transaction % does not match its balanced header',
              v_transaction_id
              USING ERRCODE = '23514';
          END IF;
          RETURN NULL;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER ledger_transactions_balanced_header_ct
        AFTER INSERT ON public.ledger_transactions
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION public.assert_ledger_transaction_balanced();
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER ledger_entries_balanced_transaction_ct
        AFTER INSERT ON public.ledger_entries
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION public.assert_ledger_transaction_balanced();
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.reject_ledger_entry_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
          RAISE EXCEPTION
            'posted ledger transactions and entries are immutable; post a reversing transaction instead'
            USING ERRCODE = '55000';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_entries_immutable_trg
        BEFORE UPDATE OR DELETE ON public.ledger_entries
        FOR EACH ROW
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_transactions_immutable_trg
        BEFORE UPDATE OR DELETE ON public.ledger_transactions
        FOR EACH ROW
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_entries_no_truncate_trg
        BEFORE TRUNCATE ON public.ledger_entries
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_transactions_no_truncate_trg
        BEFORE TRUNCATE ON public.ledger_transactions
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_no_truncate_trg ON public.ledger_transactions"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_no_truncate_trg ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_immutable_trg ON public.ledger_transactions"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_immutable_trg ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_balanced_transaction_ct ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_balanced_header_ct ON public.ledger_transactions"
    )
    op.execute("DROP FUNCTION IF EXISTS public.reject_ledger_entry_mutation()")
    op.execute("DROP FUNCTION IF EXISTS public.assert_ledger_transaction_balanced()")
    op.drop_constraint(
        "ledger_posting_account_code_ck", "ledger_entries", type_="check"
    )
    op.drop_constraint(
        "ledger_posting_positive_one_sided_ck", "ledger_entries", type_="check"
    )
    op.drop_constraint(
        "ledger_entries_transaction_id_fkey", "ledger_entries", type_="foreignkey"
    )
    op.drop_index("ix_ledger_transactions_created_at", table_name="ledger_transactions")
    op.drop_table("ledger_transactions")
",
            name="ledger_transactions_idempotency_key_hash_ck",
        ),
        sa.CheckConstraint(
            "request_hash ~ '^[0-9a-f]{64}
    )
    op.create_index(
        "ix_ledger_transactions_created_at",
        "ledger_transactions",
        ["created_at"],
    )
    op.execute("ALTER TABLE public.ledger_transactions ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM PUBLIC")
    op.execute(
        """
        DO $
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM anon';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM authenticated';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE 'GRANT SELECT, INSERT ON TABLE public.ledger_transactions TO service_role';
          END IF;
        END $;
        """
    )
    op.create_foreign_key(
        "ledger_entries_transaction_id_fkey",
        "ledger_entries",
        "ledger_transactions",
        ["transaction_id"],
        ["id"],
    )
    op.create_check_constraint(
        "ledger_posting_positive_one_sided_ck",
        "ledger_entries",
        "(debit_minor > 0 AND credit_minor = 0) OR (credit_minor > 0 AND debit_minor = 0)",
    )
    op.create_check_constraint(
        "ledger_posting_account_code_ck",
        "ledger_entries",
        "length(btrim(account_code)) >= 2",
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.assert_ledger_transaction_balanced()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_transaction_id uuid;
          v_header_currency varchar(3);
          v_header_total bigint;
          v_line_count bigint;
          v_debit numeric;
          v_credit numeric;
          v_currency_count bigint;
          v_entry_currency varchar(3);
        BEGIN
          IF TG_TABLE_NAME = 'ledger_transactions' THEN
            v_transaction_id := NEW.id;
          ELSE
            v_transaction_id := NEW.transaction_id;
          END IF;

          SELECT currency, total_minor
            INTO v_header_currency, v_header_total
            FROM public.ledger_transactions
           WHERE id = v_transaction_id;

          IF NOT FOUND THEN
            RAISE EXCEPTION 'ledger transaction header % is missing', v_transaction_id
              USING ERRCODE = '23503';
          END IF;

          SELECT count(*),
                 COALESCE(sum(debit_minor), 0),
                 COALESCE(sum(credit_minor), 0),
                 count(DISTINCT currency),
                 min(currency)
            INTO v_line_count, v_debit, v_credit, v_currency_count, v_entry_currency
            FROM public.ledger_entries
           WHERE transaction_id = v_transaction_id;

          IF v_line_count < 2
             OR v_debit <= 0
             OR v_debit <> v_credit
             OR v_debit <> v_header_total
             OR v_currency_count <> 1
             OR v_entry_currency <> v_header_currency THEN
            RAISE EXCEPTION
              'ledger transaction % does not match its balanced header',
              v_transaction_id
              USING ERRCODE = '23514';
          END IF;
          RETURN NULL;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER ledger_transactions_balanced_header_ct
        AFTER INSERT ON public.ledger_transactions
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION public.assert_ledger_transaction_balanced();
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER ledger_entries_balanced_transaction_ct
        AFTER INSERT ON public.ledger_entries
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION public.assert_ledger_transaction_balanced();
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.reject_ledger_entry_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
          RAISE EXCEPTION
            'posted ledger transactions and entries are immutable; post a reversing transaction instead'
            USING ERRCODE = '55000';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_entries_immutable_trg
        BEFORE UPDATE OR DELETE ON public.ledger_entries
        FOR EACH ROW
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_transactions_immutable_trg
        BEFORE UPDATE OR DELETE ON public.ledger_transactions
        FOR EACH ROW
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_entries_no_truncate_trg
        BEFORE TRUNCATE ON public.ledger_entries
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_transactions_no_truncate_trg
        BEFORE TRUNCATE ON public.ledger_transactions
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_no_truncate_trg ON public.ledger_transactions"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_no_truncate_trg ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_immutable_trg ON public.ledger_transactions"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_immutable_trg ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_balanced_transaction_ct ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_balanced_header_ct ON public.ledger_transactions"
    )
    op.execute("DROP FUNCTION IF EXISTS public.reject_ledger_entry_mutation()")
    op.execute("DROP FUNCTION IF EXISTS public.assert_ledger_transaction_balanced()")
    op.drop_constraint(
        "ledger_posting_account_code_ck", "ledger_entries", type_="check"
    )
    op.drop_constraint(
        "ledger_posting_positive_one_sided_ck", "ledger_entries", type_="check"
    )
    op.drop_constraint(
        "ledger_entries_transaction_id_fkey", "ledger_entries", type_="foreignkey"
    )
    op.drop_index("ix_ledger_transactions_created_at", table_name="ledger_transactions")
    op.drop_table("ledger_transactions")
",
            name="ledger_transactions_request_hash_format_ck",
        ),
    )
    op.create_index(
        "ix_ledger_transactions_created_at",
        "ledger_transactions",
        ["created_at"],
    )
    op.execute("ALTER TABLE public.ledger_transactions ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM PUBLIC")
    op.execute(
        """
        DO $
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM anon';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM authenticated';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE 'GRANT SELECT, INSERT ON TABLE public.ledger_transactions TO service_role';
          END IF;
        END $;
        """
    )
    op.create_foreign_key(
        "ledger_entries_transaction_id_fkey",
        "ledger_entries",
        "ledger_transactions",
        ["transaction_id"],
        ["id"],
    )
    op.create_check_constraint(
        "ledger_posting_positive_one_sided_ck",
        "ledger_entries",
        "(debit_minor > 0 AND credit_minor = 0) OR (credit_minor > 0 AND debit_minor = 0)",
    )
    op.create_check_constraint(
        "ledger_posting_account_code_ck",
        "ledger_entries",
        "length(btrim(account_code)) >= 2",
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.assert_ledger_transaction_balanced()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_transaction_id uuid;
          v_header_currency varchar(3);
          v_header_total bigint;
          v_line_count bigint;
          v_debit numeric;
          v_credit numeric;
          v_currency_count bigint;
          v_entry_currency varchar(3);
        BEGIN
          IF TG_TABLE_NAME = 'ledger_transactions' THEN
            v_transaction_id := NEW.id;
          ELSE
            v_transaction_id := NEW.transaction_id;
          END IF;

          SELECT currency, total_minor
            INTO v_header_currency, v_header_total
            FROM public.ledger_transactions
           WHERE id = v_transaction_id;

          IF NOT FOUND THEN
            RAISE EXCEPTION 'ledger transaction header % is missing', v_transaction_id
              USING ERRCODE = '23503';
          END IF;

          SELECT count(*),
                 COALESCE(sum(debit_minor), 0),
                 COALESCE(sum(credit_minor), 0),
                 count(DISTINCT currency),
                 min(currency)
            INTO v_line_count, v_debit, v_credit, v_currency_count, v_entry_currency
            FROM public.ledger_entries
           WHERE transaction_id = v_transaction_id;

          IF v_line_count < 2
             OR v_debit <= 0
             OR v_debit <> v_credit
             OR v_debit <> v_header_total
             OR v_currency_count <> 1
             OR v_entry_currency <> v_header_currency THEN
            RAISE EXCEPTION
              'ledger transaction % does not match its balanced header',
              v_transaction_id
              USING ERRCODE = '23514';
          END IF;
          RETURN NULL;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER ledger_transactions_balanced_header_ct
        AFTER INSERT ON public.ledger_transactions
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION public.assert_ledger_transaction_balanced();
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER ledger_entries_balanced_transaction_ct
        AFTER INSERT ON public.ledger_entries
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION public.assert_ledger_transaction_balanced();
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.reject_ledger_entry_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
          RAISE EXCEPTION
            'posted ledger transactions and entries are immutable; post a reversing transaction instead'
            USING ERRCODE = '55000';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_entries_immutable_trg
        BEFORE UPDATE OR DELETE ON public.ledger_entries
        FOR EACH ROW
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_transactions_immutable_trg
        BEFORE UPDATE OR DELETE ON public.ledger_transactions
        FOR EACH ROW
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_entries_no_truncate_trg
        BEFORE TRUNCATE ON public.ledger_entries
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_transactions_no_truncate_trg
        BEFORE TRUNCATE ON public.ledger_transactions
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_no_truncate_trg ON public.ledger_transactions"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_no_truncate_trg ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_immutable_trg ON public.ledger_transactions"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_immutable_trg ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_balanced_transaction_ct ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_balanced_header_ct ON public.ledger_transactions"
    )
    op.execute("DROP FUNCTION IF EXISTS public.reject_ledger_entry_mutation()")
    op.execute("DROP FUNCTION IF EXISTS public.assert_ledger_transaction_balanced()")
    op.drop_constraint(
        "ledger_posting_account_code_ck", "ledger_entries", type_="check"
    )
    op.drop_constraint(
        "ledger_posting_positive_one_sided_ck", "ledger_entries", type_="check"
    )
    op.drop_constraint(
        "ledger_entries_transaction_id_fkey", "ledger_entries", type_="foreignkey"
    )
    op.drop_index("ix_ledger_transactions_created_at", table_name="ledger_transactions")
    op.drop_table("ledger_transactions")
",
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.assert_ledger_transaction_balanced()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_transaction_id uuid;
          v_header_currency varchar(3);
          v_header_total bigint;
          v_line_count bigint;
          v_debit numeric;
          v_credit numeric;
          v_currency_count bigint;
          v_entry_currency varchar(3);
        BEGIN
          IF TG_TABLE_NAME = 'ledger_transactions' THEN
            v_transaction_id := NEW.id;
          ELSE
            v_transaction_id := NEW.transaction_id;
          END IF;

          SELECT currency, total_minor
            INTO v_header_currency, v_header_total
            FROM public.ledger_transactions
           WHERE id = v_transaction_id;

          IF NOT FOUND THEN
            RAISE EXCEPTION 'ledger transaction header % is missing', v_transaction_id
              USING ERRCODE = '23503';
          END IF;

          SELECT count(*),
                 COALESCE(sum(debit_minor), 0),
                 COALESCE(sum(credit_minor), 0),
                 count(DISTINCT currency),
                 min(currency)
            INTO v_line_count, v_debit, v_credit, v_currency_count, v_entry_currency
            FROM public.ledger_entries
           WHERE transaction_id = v_transaction_id;

          IF v_line_count < 2
             OR v_debit <= 0
             OR v_debit <> v_credit
             OR v_debit <> v_header_total
             OR v_currency_count <> 1
             OR v_entry_currency <> v_header_currency THEN
            RAISE EXCEPTION
              'ledger transaction % does not match its balanced header',
              v_transaction_id
              USING ERRCODE = '23514';
          END IF;
          RETURN NULL;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER ledger_transactions_balanced_header_ct
        AFTER INSERT ON public.ledger_transactions
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION public.assert_ledger_transaction_balanced();
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER ledger_entries_balanced_transaction_ct
        AFTER INSERT ON public.ledger_entries
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION public.assert_ledger_transaction_balanced();
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.reject_ledger_entry_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
          RAISE EXCEPTION
            'posted ledger transactions and entries are immutable; post a reversing transaction instead'
            USING ERRCODE = '55000';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_entries_immutable_trg
        BEFORE UPDATE OR DELETE ON public.ledger_entries
        FOR EACH ROW
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_transactions_immutable_trg
        BEFORE UPDATE OR DELETE ON public.ledger_transactions
        FOR EACH ROW
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_entries_no_truncate_trg
        BEFORE TRUNCATE ON public.ledger_entries
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_transactions_no_truncate_trg
        BEFORE TRUNCATE ON public.ledger_transactions
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_no_truncate_trg ON public.ledger_transactions"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_no_truncate_trg ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_immutable_trg ON public.ledger_transactions"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_immutable_trg ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_balanced_transaction_ct ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_balanced_header_ct ON public.ledger_transactions"
    )
    op.execute("DROP FUNCTION IF EXISTS public.reject_ledger_entry_mutation()")
    op.execute("DROP FUNCTION IF EXISTS public.assert_ledger_transaction_balanced()")
    op.drop_constraint(
        "ledger_posting_account_code_ck", "ledger_entries", type_="check"
    )
    op.drop_constraint(
        "ledger_posting_positive_one_sided_ck", "ledger_entries", type_="check"
    )
    op.drop_constraint(
        "ledger_entries_transaction_id_fkey", "ledger_entries", type_="foreignkey"
    )
    op.drop_index("ix_ledger_transactions_created_at", table_name="ledger_transactions")
    op.drop_table("ledger_transactions")
",
            name="ledger_transactions_currency_format_ck",
        ),
        sa.CheckConstraint(
            "idempotency_key ~ '^ledger:[0-9a-f]{64}
    )
    op.create_index(
        "ix_ledger_transactions_created_at",
        "ledger_transactions",
        ["created_at"],
    )
    op.execute("ALTER TABLE public.ledger_transactions ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM PUBLIC")
    op.execute(
        """
        DO $
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM anon';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM authenticated';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE 'GRANT SELECT, INSERT ON TABLE public.ledger_transactions TO service_role';
          END IF;
        END $;
        """
    )
    op.create_foreign_key(
        "ledger_entries_transaction_id_fkey",
        "ledger_entries",
        "ledger_transactions",
        ["transaction_id"],
        ["id"],
    )
    op.create_check_constraint(
        "ledger_posting_positive_one_sided_ck",
        "ledger_entries",
        "(debit_minor > 0 AND credit_minor = 0) OR (credit_minor > 0 AND debit_minor = 0)",
    )
    op.create_check_constraint(
        "ledger_posting_account_code_ck",
        "ledger_entries",
        "length(btrim(account_code)) >= 2",
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.assert_ledger_transaction_balanced()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_transaction_id uuid;
          v_header_currency varchar(3);
          v_header_total bigint;
          v_line_count bigint;
          v_debit numeric;
          v_credit numeric;
          v_currency_count bigint;
          v_entry_currency varchar(3);
        BEGIN
          IF TG_TABLE_NAME = 'ledger_transactions' THEN
            v_transaction_id := NEW.id;
          ELSE
            v_transaction_id := NEW.transaction_id;
          END IF;

          SELECT currency, total_minor
            INTO v_header_currency, v_header_total
            FROM public.ledger_transactions
           WHERE id = v_transaction_id;

          IF NOT FOUND THEN
            RAISE EXCEPTION 'ledger transaction header % is missing', v_transaction_id
              USING ERRCODE = '23503';
          END IF;

          SELECT count(*),
                 COALESCE(sum(debit_minor), 0),
                 COALESCE(sum(credit_minor), 0),
                 count(DISTINCT currency),
                 min(currency)
            INTO v_line_count, v_debit, v_credit, v_currency_count, v_entry_currency
            FROM public.ledger_entries
           WHERE transaction_id = v_transaction_id;

          IF v_line_count < 2
             OR v_debit <= 0
             OR v_debit <> v_credit
             OR v_debit <> v_header_total
             OR v_currency_count <> 1
             OR v_entry_currency <> v_header_currency THEN
            RAISE EXCEPTION
              'ledger transaction % does not match its balanced header',
              v_transaction_id
              USING ERRCODE = '23514';
          END IF;
          RETURN NULL;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER ledger_transactions_balanced_header_ct
        AFTER INSERT ON public.ledger_transactions
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION public.assert_ledger_transaction_balanced();
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER ledger_entries_balanced_transaction_ct
        AFTER INSERT ON public.ledger_entries
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION public.assert_ledger_transaction_balanced();
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.reject_ledger_entry_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
          RAISE EXCEPTION
            'posted ledger transactions and entries are immutable; post a reversing transaction instead'
            USING ERRCODE = '55000';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_entries_immutable_trg
        BEFORE UPDATE OR DELETE ON public.ledger_entries
        FOR EACH ROW
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_transactions_immutable_trg
        BEFORE UPDATE OR DELETE ON public.ledger_transactions
        FOR EACH ROW
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_entries_no_truncate_trg
        BEFORE TRUNCATE ON public.ledger_entries
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_transactions_no_truncate_trg
        BEFORE TRUNCATE ON public.ledger_transactions
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_no_truncate_trg ON public.ledger_transactions"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_no_truncate_trg ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_immutable_trg ON public.ledger_transactions"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_immutable_trg ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_balanced_transaction_ct ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_balanced_header_ct ON public.ledger_transactions"
    )
    op.execute("DROP FUNCTION IF EXISTS public.reject_ledger_entry_mutation()")
    op.execute("DROP FUNCTION IF EXISTS public.assert_ledger_transaction_balanced()")
    op.drop_constraint(
        "ledger_posting_account_code_ck", "ledger_entries", type_="check"
    )
    op.drop_constraint(
        "ledger_posting_positive_one_sided_ck", "ledger_entries", type_="check"
    )
    op.drop_constraint(
        "ledger_entries_transaction_id_fkey", "ledger_entries", type_="foreignkey"
    )
    op.drop_index("ix_ledger_transactions_created_at", table_name="ledger_transactions")
    op.drop_table("ledger_transactions")
",
            name="ledger_transactions_idempotency_key_hash_ck",
        ),
        sa.CheckConstraint(
            "request_hash ~ '^[0-9a-f]{64}
    )
    op.create_index(
        "ix_ledger_transactions_created_at",
        "ledger_transactions",
        ["created_at"],
    )
    op.execute("ALTER TABLE public.ledger_transactions ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM PUBLIC")
    op.execute(
        """
        DO $
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM anon';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM authenticated';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE 'GRANT SELECT, INSERT ON TABLE public.ledger_transactions TO service_role';
          END IF;
        END $;
        """
    )
    op.create_foreign_key(
        "ledger_entries_transaction_id_fkey",
        "ledger_entries",
        "ledger_transactions",
        ["transaction_id"],
        ["id"],
    )
    op.create_check_constraint(
        "ledger_posting_positive_one_sided_ck",
        "ledger_entries",
        "(debit_minor > 0 AND credit_minor = 0) OR (credit_minor > 0 AND debit_minor = 0)",
    )
    op.create_check_constraint(
        "ledger_posting_account_code_ck",
        "ledger_entries",
        "length(btrim(account_code)) >= 2",
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.assert_ledger_transaction_balanced()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_transaction_id uuid;
          v_header_currency varchar(3);
          v_header_total bigint;
          v_line_count bigint;
          v_debit numeric;
          v_credit numeric;
          v_currency_count bigint;
          v_entry_currency varchar(3);
        BEGIN
          IF TG_TABLE_NAME = 'ledger_transactions' THEN
            v_transaction_id := NEW.id;
          ELSE
            v_transaction_id := NEW.transaction_id;
          END IF;

          SELECT currency, total_minor
            INTO v_header_currency, v_header_total
            FROM public.ledger_transactions
           WHERE id = v_transaction_id;

          IF NOT FOUND THEN
            RAISE EXCEPTION 'ledger transaction header % is missing', v_transaction_id
              USING ERRCODE = '23503';
          END IF;

          SELECT count(*),
                 COALESCE(sum(debit_minor), 0),
                 COALESCE(sum(credit_minor), 0),
                 count(DISTINCT currency),
                 min(currency)
            INTO v_line_count, v_debit, v_credit, v_currency_count, v_entry_currency
            FROM public.ledger_entries
           WHERE transaction_id = v_transaction_id;

          IF v_line_count < 2
             OR v_debit <= 0
             OR v_debit <> v_credit
             OR v_debit <> v_header_total
             OR v_currency_count <> 1
             OR v_entry_currency <> v_header_currency THEN
            RAISE EXCEPTION
              'ledger transaction % does not match its balanced header',
              v_transaction_id
              USING ERRCODE = '23514';
          END IF;
          RETURN NULL;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER ledger_transactions_balanced_header_ct
        AFTER INSERT ON public.ledger_transactions
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION public.assert_ledger_transaction_balanced();
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER ledger_entries_balanced_transaction_ct
        AFTER INSERT ON public.ledger_entries
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION public.assert_ledger_transaction_balanced();
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.reject_ledger_entry_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
          RAISE EXCEPTION
            'posted ledger transactions and entries are immutable; post a reversing transaction instead'
            USING ERRCODE = '55000';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_entries_immutable_trg
        BEFORE UPDATE OR DELETE ON public.ledger_entries
        FOR EACH ROW
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_transactions_immutable_trg
        BEFORE UPDATE OR DELETE ON public.ledger_transactions
        FOR EACH ROW
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_entries_no_truncate_trg
        BEFORE TRUNCATE ON public.ledger_entries
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_transactions_no_truncate_trg
        BEFORE TRUNCATE ON public.ledger_transactions
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_no_truncate_trg ON public.ledger_transactions"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_no_truncate_trg ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_immutable_trg ON public.ledger_transactions"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_immutable_trg ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_balanced_transaction_ct ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_balanced_header_ct ON public.ledger_transactions"
    )
    op.execute("DROP FUNCTION IF EXISTS public.reject_ledger_entry_mutation()")
    op.execute("DROP FUNCTION IF EXISTS public.assert_ledger_transaction_balanced()")
    op.drop_constraint(
        "ledger_posting_account_code_ck", "ledger_entries", type_="check"
    )
    op.drop_constraint(
        "ledger_posting_positive_one_sided_ck", "ledger_entries", type_="check"
    )
    op.drop_constraint(
        "ledger_entries_transaction_id_fkey", "ledger_entries", type_="foreignkey"
    )
    op.drop_index("ix_ledger_transactions_created_at", table_name="ledger_transactions")
    op.drop_table("ledger_transactions")
",
            name="ledger_transactions_request_hash_format_ck",
        ),
    )
    op.create_index(
        "ix_ledger_transactions_created_at",
        "ledger_transactions",
        ["created_at"],
    )
    op.execute("ALTER TABLE public.ledger_transactions ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM PUBLIC")
    op.execute(
        """
        DO $
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM anon';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM authenticated';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE 'GRANT SELECT, INSERT ON TABLE public.ledger_transactions TO service_role';
          END IF;
        END $;
        """
    )
    op.create_foreign_key(
        "ledger_entries_transaction_id_fkey",
        "ledger_entries",
        "ledger_transactions",
        ["transaction_id"],
        ["id"],
    )
    op.create_check_constraint(
        "ledger_posting_positive_one_sided_ck",
        "ledger_entries",
        "(debit_minor > 0 AND credit_minor = 0) OR (credit_minor > 0 AND debit_minor = 0)",
    )
    op.create_check_constraint(
        "ledger_posting_account_code_ck",
        "ledger_entries",
        "length(btrim(account_code)) >= 2",
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.assert_ledger_transaction_balanced()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_transaction_id uuid;
          v_header_currency varchar(3);
          v_header_total bigint;
          v_line_count bigint;
          v_debit numeric;
          v_credit numeric;
          v_currency_count bigint;
          v_entry_currency varchar(3);
        BEGIN
          IF TG_TABLE_NAME = 'ledger_transactions' THEN
            v_transaction_id := NEW.id;
          ELSE
            v_transaction_id := NEW.transaction_id;
          END IF;

          SELECT currency, total_minor
            INTO v_header_currency, v_header_total
            FROM public.ledger_transactions
           WHERE id = v_transaction_id;

          IF NOT FOUND THEN
            RAISE EXCEPTION 'ledger transaction header % is missing', v_transaction_id
              USING ERRCODE = '23503';
          END IF;

          SELECT count(*),
                 COALESCE(sum(debit_minor), 0),
                 COALESCE(sum(credit_minor), 0),
                 count(DISTINCT currency),
                 min(currency)
            INTO v_line_count, v_debit, v_credit, v_currency_count, v_entry_currency
            FROM public.ledger_entries
           WHERE transaction_id = v_transaction_id;

          IF v_line_count < 2
             OR v_debit <= 0
             OR v_debit <> v_credit
             OR v_debit <> v_header_total
             OR v_currency_count <> 1
             OR v_entry_currency <> v_header_currency THEN
            RAISE EXCEPTION
              'ledger transaction % does not match its balanced header',
              v_transaction_id
              USING ERRCODE = '23514';
          END IF;
          RETURN NULL;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER ledger_transactions_balanced_header_ct
        AFTER INSERT ON public.ledger_transactions
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION public.assert_ledger_transaction_balanced();
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER ledger_entries_balanced_transaction_ct
        AFTER INSERT ON public.ledger_entries
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION public.assert_ledger_transaction_balanced();
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.reject_ledger_entry_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
          RAISE EXCEPTION
            'posted ledger transactions and entries are immutable; post a reversing transaction instead'
            USING ERRCODE = '55000';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_entries_immutable_trg
        BEFORE UPDATE OR DELETE ON public.ledger_entries
        FOR EACH ROW
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_transactions_immutable_trg
        BEFORE UPDATE OR DELETE ON public.ledger_transactions
        FOR EACH ROW
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_entries_no_truncate_trg
        BEFORE TRUNCATE ON public.ledger_entries
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_transactions_no_truncate_trg
        BEFORE TRUNCATE ON public.ledger_transactions
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_ledger_entry_mutation();
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_no_truncate_trg ON public.ledger_transactions"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_no_truncate_trg ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_immutable_trg ON public.ledger_transactions"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_immutable_trg ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_balanced_transaction_ct ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_transactions_balanced_header_ct ON public.ledger_transactions"
    )
    op.execute("DROP FUNCTION IF EXISTS public.reject_ledger_entry_mutation()")
    op.execute("DROP FUNCTION IF EXISTS public.assert_ledger_transaction_balanced()")
    op.drop_constraint(
        "ledger_posting_account_code_ck", "ledger_entries", type_="check"
    )
    op.drop_constraint(
        "ledger_posting_positive_one_sided_ck", "ledger_entries", type_="check"
    )
    op.drop_constraint(
        "ledger_entries_transaction_id_fkey", "ledger_entries", type_="foreignkey"
    )
    op.drop_index("ix_ledger_transactions_created_at", table_name="ledger_transactions")
    op.drop_table("ledger_transactions")
