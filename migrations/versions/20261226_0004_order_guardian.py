"""add order guardian event log and guarded unpaid cancellation

Revision ID: 20261226_0004
Revises: 20261226_0003
Create Date: 2026-12-26
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261226_0004"
down_revision = "20261226_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("idempotency_key", sa.String(255), nullable=False, unique=True),
        sa.Column("product_sku", sa.String(64), nullable=False),
        sa.Column("supplier_id", postgresql.UUID(as_uuid=True)),
        sa.Column("destination_country", sa.String(2), nullable=False),
        sa.Column("status", sa.String(48), nullable=False, server_default="pending_payment"),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
        sa.Column("payment_status", sa.String(32), nullable=False, server_default="unpaid"),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("amount_minor >= 0", name="orders_nonnegative_amount_ck"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="orders_currency_format_ck"),
        sa.CheckConstraint(
            "status IN ('pending_payment', 'cancelled', 'payment_confirmed', "
            "'supplier_submitted', 'processing', 'completed', 'failed', "
            "'refund_pending', 'refunded')",
            name="orders_status_allowed_ck",
        ),
        sa.CheckConstraint(
            "payment_status = 'unpaid'",
            name="orders_payment_unpaid_only_ck",
        ),
    )
    op.create_index("ix_orders_status_created_at", "orders", ["status", "created_at"])

    op.create_table(
        "order_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("idempotency_key", sa.String(80), nullable=False, unique=True),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("from_status", sa.String(48), nullable=False),
        sa.Column("to_status", sa.String(48), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("actor_id", sa.String(128), nullable=False),
        sa.Column("reason", sa.String(255), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], name="order_events_order_id_fkey"),
        sa.CheckConstraint(
            "idempotency_key ~ '^order.cancel:[0-9a-f]{64}$'",
            name="order_events_idempotency_key_hash_ck",
        ),
        sa.CheckConstraint(
            "request_hash ~ '^[0-9a-f]{64}$'",
            name="order_events_request_hash_format_ck",
        ),
        sa.CheckConstraint(
            "from_status = 'pending_payment' AND to_status = 'cancelled' "
            "AND action = 'order.cancelled'",
            name="order_events_cancel_transition_only_ck",
        ),
        sa.CheckConstraint(
            "length(btrim(reason)) BETWEEN 5 AND 255",
            name="order_events_reason_length_ck",
        ),
    )
    op.create_index("ix_order_events_order_created_at", "order_events", ["order_id", "created_at"])

    op.execute("ALTER TABLE public.order_events ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.order_events FROM PUBLIC")
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.order_events FROM anon';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.order_events FROM authenticated';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE 'GRANT SELECT, INSERT ON TABLE public.order_events TO service_role';
          END IF;
        END $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.assert_order_event_matches_order()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_status varchar(48);
        BEGIN
          SELECT status INTO v_status
            FROM public.orders
           WHERE id = NEW.order_id;
          IF NOT FOUND OR v_status IS DISTINCT FROM NEW.to_status THEN
            RAISE EXCEPTION 'order event does not match persisted order status'
              USING ERRCODE = '23514';
          END IF;
          RETURN NULL;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER order_events_match_order_status_ct
        AFTER INSERT ON public.order_events
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION public.assert_order_event_matches_order();
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.require_order_event_for_status_change()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
          IF NEW.status IS DISTINCT FROM OLD.status
             AND NOT EXISTS (
               SELECT 1
                 FROM public.order_events
                WHERE order_id = NEW.id
                  AND from_status = OLD.status
                  AND to_status = NEW.status
             ) THEN
            RAISE EXCEPTION 'order status changes require a matching order event'
              USING ERRCODE = '55000';
          END IF;
          RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER orders_require_event_for_status_change_trg
        BEFORE UPDATE OF status ON public.orders
        FOR EACH ROW
        EXECUTE FUNCTION public.require_order_event_for_status_change();
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.reject_order_payment_status_change()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
          IF NEW.payment_status IS DISTINCT FROM OLD.payment_status THEN
            RAISE EXCEPTION 'payment status is locked until a verified payment provider is enabled'
              USING ERRCODE = '55000';
          END IF;
          RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER orders_payment_status_locked_trg
        BEFORE UPDATE OF payment_status ON public.orders
        FOR EACH ROW
        EXECUTE FUNCTION public.reject_order_payment_status_change();
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.require_unpaid_initial_order()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
          IF NEW.status <> 'pending_payment' OR NEW.payment_status <> 'unpaid' THEN
            RAISE EXCEPTION 'new orders must start pending_payment and unpaid'
              USING ERRCODE = '55000';
          END IF;
          RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER orders_initial_state_guard_trg
        BEFORE INSERT ON public.orders
        FOR EACH ROW
        EXECUTE FUNCTION public.require_unpaid_initial_order();
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.reject_order_event_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
          RAISE EXCEPTION 'order event history is immutable'
            USING ERRCODE = '55000';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER order_events_immutable_trg
        BEFORE UPDATE OR DELETE ON public.order_events
        FOR EACH ROW
        EXECUTE FUNCTION public.reject_order_event_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER order_events_no_truncate_trg
        BEFORE TRUNCATE ON public.order_events
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_order_event_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS order_events_no_truncate_trg ON public.order_events")
    op.execute("DROP TRIGGER IF EXISTS order_events_immutable_trg ON public.order_events")
    op.execute("DROP TRIGGER IF EXISTS orders_initial_state_guard_trg ON public.orders")
    op.execute("DROP TRIGGER IF EXISTS orders_payment_status_locked_trg ON public.orders")
    op.execute("DROP TRIGGER IF EXISTS orders_require_event_for_status_change_trg ON public.orders")
    op.execute("DROP TRIGGER IF EXISTS order_events_match_order_status_ct ON public.order_events")
    op.execute("DROP FUNCTION IF EXISTS public.reject_order_event_mutation()")
    op.execute("DROP FUNCTION IF EXISTS public.require_unpaid_initial_order()")
    op.execute("DROP FUNCTION IF EXISTS public.reject_order_payment_status_change()")
    op.execute("DROP FUNCTION IF EXISTS public.require_order_event_for_status_change()")
    op.execute("DROP FUNCTION IF EXISTS public.assert_order_event_matches_order()")
    op.drop_index("ix_order_events_order_created_at", table_name="order_events")
    op.drop_table("order_events")
    op.drop_index("ix_orders_status_created_at", table_name="orders")
    op.drop_table("orders")
