"""catalog persistence and enforceable double-entry ledger invariants

Revision ID: 20261224_0002
Revises: 20261224_0001
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261224_0002"
down_revision = "20261224_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "suppliers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("code", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('pending', 'active', 'suspended', 'rejected')",
            name="ck_suppliers_status",
        ),
    )
    op.create_table(
        "categories",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("parent_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("categories.id", ondelete="RESTRICT")),
        sa.Column("slug", sa.String(120), nullable=False, unique=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "products",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("sku", sa.String(100), nullable=False, unique=True),
        sa.Column("name", sa.String(240), nullable=False),
        sa.Column("supplier_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("category_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("categories.id", ondelete="RESTRICT")),
        sa.Column("price_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("price_minor > 0", name="ck_products_price_positive"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="ck_products_currency_iso"),
        sa.CheckConstraint("status IN ('draft', 'active', 'archived')", name="ck_products_status"),
    )

    op.create_table(
        "ledger_transactions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("idempotency_key", sa.String(255), nullable=False),
        sa.Column("reference_type", sa.String(64), nullable=False),
        sa.Column("reference_id", sa.String(128), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("idempotency_key", name="uq_ledger_transactions_idempotency"),
        sa.CheckConstraint("amount_minor > 0", name="ck_ledger_transactions_amount_positive"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="ck_ledger_transactions_currency_iso"),
        sa.CheckConstraint("status IN ('pending', 'posted', 'reversed')", name="ck_ledger_transactions_status"),
    )
    op.create_foreign_key(
        "fk_ledger_entries_transaction",
        "ledger_entries",
        "ledger_transactions",
        ["transaction_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_ledger_entries_one_sided_positive",
        "ledger_entries",
        "(debit_minor > 0 AND credit_minor = 0) OR (credit_minor > 0 AND debit_minor = 0)",
    )
    op.create_check_constraint(
        "ck_ledger_entries_currency_iso",
        "ledger_entries",
        "currency ~ '^[A-Z]{3}$'",
    )
    op.drop_constraint("idempotency_records_pkey", "idempotency_records", type_="primary")
    op.create_primary_key("pk_idempotency_scope_key", "idempotency_records", ["scope", "key"])

    # API-only access: direct Supabase anon/authenticated roles receive no row policies.
    # The trusted server database role remains responsible for authorization.
    for table_name in (
        "audit_events",
        "idempotency_records",
        "ledger_entries",
        "ledger_transactions",
        "suppliers",
        "categories",
        "products",
    ):
        op.execute(f"ALTER TABLE public.{table_name} ENABLE ROW LEVEL SECURITY")

    op.execute("""
    CREATE FUNCTION public.gr000kdz_assert_ledger_balanced()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
      target_id uuid;
      expected_amount bigint;
      expected_currency text;
      current_status text;
      debit_total bigint;
      credit_total bigint;
      entry_count bigint;
    BEGIN
      IF TG_TABLE_NAME = 'ledger_transactions' THEN
        target_id := NEW.id;
      ELSIF TG_OP = 'DELETE' THEN
        target_id := OLD.transaction_id;
      ELSE
        target_id := NEW.transaction_id;
      END IF;

      SELECT amount_minor, currency, status
        INTO expected_amount, expected_currency, current_status
        FROM public.ledger_transactions
        WHERE id = target_id;

      IF NOT FOUND OR current_status <> 'posted' THEN
        RETURN NULL;
      END IF;

      SELECT count(*), coalesce(sum(debit_minor), 0), coalesce(sum(credit_minor), 0)
        INTO entry_count, debit_total, credit_total
        FROM public.ledger_entries
        WHERE transaction_id = target_id;

      IF entry_count < 2
         OR debit_total <> expected_amount
         OR credit_total <> expected_amount
         OR EXISTS (
           SELECT 1 FROM public.ledger_entries
           WHERE transaction_id = target_id AND currency <> expected_currency
         ) THEN
        RAISE EXCEPTION 'ledger transaction % is not balanced', target_id
          USING ERRCODE = '23514';
      END IF;
      RETURN NULL;
    END;
    $$;
    """)

    op.execute("""
    CREATE CONSTRAINT TRIGGER trg_ledger_transaction_balanced
    AFTER INSERT OR UPDATE ON public.ledger_transactions
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION public.gr000kdz_assert_ledger_balanced();
    """)
    op.execute("""
    CREATE CONSTRAINT TRIGGER trg_ledger_entries_balanced
    AFTER INSERT OR UPDATE OR DELETE ON public.ledger_entries
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION public.gr000kdz_assert_ledger_balanced();
    """)

    op.execute("""
    CREATE FUNCTION public.gr000kdz_prevent_posted_ledger_mutation()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $fn$
    DECLARE
      target_id uuid;
      current_status text;
    BEGIN
      IF TG_OP = 'INSERT' THEN
        target_id := NEW.transaction_id;
      ELSE
        target_id := OLD.transaction_id;
      END IF;

      IF TG_OP = 'UPDATE' AND NEW.transaction_id <> OLD.transaction_id THEN
        RAISE EXCEPTION 'ledger entries cannot be moved between transactions'
          USING ERRCODE = '55000';
      END IF;

      SELECT status INTO current_status
        FROM public.ledger_transactions
        WHERE id = target_id;

      IF current_status = 'posted' THEN
        RAISE EXCEPTION 'posted ledger entries are immutable; create a reversal transaction'
          USING ERRCODE = '55000';
      END IF;

      IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
      RETURN NEW;
    END;
    $fn$;
    """)
    op.execute("""
    CREATE TRIGGER trg_ledger_entries_immutable
    BEFORE INSERT OR UPDATE OR DELETE ON public.ledger_entries
    FOR EACH ROW EXECUTE FUNCTION public.gr000kdz_prevent_posted_ledger_mutation();
    """)

    op.execute("""
    CREATE FUNCTION public.gr000kdz_prevent_posted_transaction_mutation()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $fn$
    BEGIN
      IF OLD.status = 'posted' THEN
        RAISE EXCEPTION 'posted ledger transactions are immutable; create a reversal transaction'
          USING ERRCODE = '55000';
      END IF;
      IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
      RETURN NEW;
    END;
    $fn$;
    """)
    op.execute("""
    CREATE TRIGGER trg_ledger_transactions_immutable
    BEFORE UPDATE OR DELETE ON public.ledger_transactions
    FOR EACH ROW EXECUTE FUNCTION public.gr000kdz_prevent_posted_transaction_mutation();
    """)

    op.execute("""
    CREATE FUNCTION public.gr000kdz_audit_immutable()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
      RAISE EXCEPTION 'audit events are append-only'
        USING ERRCODE = '55000';
    END;
    $$;
    """)
    op.execute("""
    CREATE TRIGGER trg_audit_events_immutable
    BEFORE UPDATE OR DELETE ON public.audit_events
    FOR EACH ROW EXECUTE FUNCTION public.gr000kdz_audit_immutable();
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_audit_events_immutable ON public.audit_events")
    op.execute("DROP TRIGGER IF EXISTS trg_ledger_transactions_immutable ON public.ledger_transactions")
    op.execute("DROP FUNCTION IF EXISTS public.gr000kdz_prevent_posted_transaction_mutation()")
    op.execute("DROP FUNCTION IF EXISTS public.gr000kdz_audit_immutable()")
    op.execute("DROP TRIGGER IF EXISTS trg_ledger_entries_immutable ON public.ledger_entries")
    op.execute("DROP FUNCTION IF EXISTS public.gr000kdz_prevent_posted_ledger_mutation()")
    op.execute("DROP TRIGGER IF EXISTS trg_ledger_entries_balanced ON public.ledger_entries")
    op.execute("DROP TRIGGER IF EXISTS trg_ledger_transaction_balanced ON public.ledger_transactions")
    op.execute("DROP FUNCTION IF EXISTS public.gr000kdz_assert_ledger_balanced()")
    for table_name in ("audit_events", "idempotency_records", "ledger_entries"):
        op.execute(f"ALTER TABLE public.{table_name} DISABLE ROW LEVEL SECURITY")
    op.drop_constraint("pk_idempotency_scope_key", "idempotency_records", type_="primary")
    op.create_primary_key("idempotency_records_pkey", "idempotency_records", ["key"])
    op.drop_constraint("ck_ledger_entries_currency_iso", "ledger_entries", type_="check")
    op.drop_constraint("ck_ledger_entries_one_sided_positive", "ledger_entries", type_="check")
    op.drop_constraint("fk_ledger_entries_transaction", "ledger_entries", type_="foreignkey")
    op.drop_table("ledger_transactions")
    op.drop_table("products")
    op.drop_table("categories")
    op.drop_table("suppliers")
