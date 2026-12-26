"""enforce balanced and immutable ledger postings

Revision ID: 20261227_0001
Revises: 20261224_0001
Create Date: 2026-12-27
"""

from alembic import op

revision = "20261227_0001"
down_revision = "20261224_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'ledger_posting_positive_one_sided_ck'
              AND conrelid = 'public.ledger_entries'::regclass
          ) THEN
            ALTER TABLE public.ledger_entries
              ADD CONSTRAINT ledger_posting_positive_one_sided_ck
              CHECK (
                (debit_minor > 0 AND credit_minor = 0)
                OR (credit_minor > 0 AND debit_minor = 0)
              ) NOT VALID;
          END IF;
          IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'ledger_posting_account_code_ck'
              AND conrelid = 'public.ledger_entries'::regclass
          ) THEN
            ALTER TABLE public.ledger_entries
              ADD CONSTRAINT ledger_posting_account_code_ck
              CHECK (length(btrim(account_code)) >= 2) NOT VALID;
          END IF;
        END $$;
        """
    )
    op.execute(
        "ALTER TABLE public.ledger_entries "
        "VALIDATE CONSTRAINT ledger_posting_positive_one_sided_ck"
    )
    op.execute(
        "ALTER TABLE public.ledger_entries "
        "VALIDATE CONSTRAINT ledger_posting_account_code_ck"
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.assert_ledger_transaction_balanced()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_line_count bigint;
          v_debit numeric;
          v_credit numeric;
          v_currency_count bigint;
        BEGIN
          SELECT count(*),
                 COALESCE(sum(debit_minor), 0),
                 COALESCE(sum(credit_minor), 0),
                 count(DISTINCT currency)
            INTO v_line_count, v_debit, v_credit, v_currency_count
            FROM public.ledger_entries
           WHERE transaction_id = NEW.transaction_id;

          IF v_line_count < 2
             OR v_debit <= 0
             OR v_debit <> v_credit
             OR v_currency_count <> 1 THEN
            RAISE EXCEPTION
              'ledger transaction % must have at least two lines, one currency, and equal positive debit/credit totals',
              NEW.transaction_id
              USING ERRCODE = '23514';
          END IF;
          RETURN NULL;
        END;
        $$;
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM pg_trigger
            WHERE tgname = 'ledger_entries_balanced_transaction_ct'
              AND tgrelid = 'public.ledger_entries'::regclass
          ) THEN
            CREATE CONSTRAINT TRIGGER ledger_entries_balanced_transaction_ct
            AFTER INSERT ON public.ledger_entries
            DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW
            EXECUTE FUNCTION public.assert_ledger_transaction_balanced();
          END IF;
        END $$;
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
            'ledger entries are immutable; post a reversing transaction instead'
            USING ERRCODE = '55000';
        END;
        $$;
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM pg_trigger
            WHERE tgname = 'ledger_entries_immutable_trg'
              AND tgrelid = 'public.ledger_entries'::regclass
          ) THEN
            CREATE TRIGGER ledger_entries_immutable_trg
            BEFORE UPDATE OR DELETE ON public.ledger_entries
            FOR EACH ROW
            EXECUTE FUNCTION public.reject_ledger_entry_mutation();
          END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_immutable_trg ON public.ledger_entries"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS ledger_entries_balanced_transaction_ct ON public.ledger_entries"
    )
    op.execute("DROP FUNCTION IF EXISTS public.reject_ledger_entry_mutation()")
    op.execute("DROP FUNCTION IF EXISTS public.assert_ledger_transaction_balanced()")
    op.execute(
        "ALTER TABLE public.ledger_entries "
        "DROP CONSTRAINT IF EXISTS ledger_posting_account_code_ck"
    )
    op.execute(
        "ALTER TABLE public.ledger_entries "
        "DROP CONSTRAINT IF EXISTS ledger_posting_positive_one_sided_ck"
    )
