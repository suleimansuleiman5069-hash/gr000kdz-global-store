"""harden service-role table privileges

Revision ID: 20261226_0011
Revises: 20261226_0010
Create Date: 2026-12-26
"""
from alembic import op

revision = "20261226_0011"
down_revision = "20261226_0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        DECLARE table_name text;
        BEGIN
          FOREACH table_name IN ARRAY ARRAY[
            'audit_events','digital_assets','digital_delivery_outbox',
            'idempotency_records','ledger_accounts','ledger_entries',
            'ledger_transactions','loyalty_ledger_entries',
            'loyalty_monthly_notices','orders','products','referrals',
            'reward_redemptions','agent_applications','suppliers','telegram_users'
          ] LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
              EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM service_role', table_name);
            END IF;
            EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM PUBLIC', table_name);
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
              EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM anon', table_name);
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
              EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM authenticated', table_name);
            END IF;
          END LOOP;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            GRANT SELECT, INSERT ON public.audit_events,
              public.ledger_accounts, public.ledger_entries, public.ledger_transactions,
              public.loyalty_ledger_entries TO service_role;
            GRANT SELECT, INSERT, UPDATE ON public.digital_assets,
              public.digital_delivery_outbox, public.idempotency_records,
              public.loyalty_monthly_notices, public.orders, public.products,
              public.referrals, public.reward_redemptions, public.agent_applications,
              public.suppliers, public.telegram_users TO service_role;
          END IF;
        END $$;
        """
    )


def downgrade() -> None:
    raise RuntimeError("Privilege hardening is intentionally irreversible; restore grants explicitly if required.")
