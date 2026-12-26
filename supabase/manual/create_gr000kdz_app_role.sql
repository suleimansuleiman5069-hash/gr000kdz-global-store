-- GR000KdZ production application role.
-- Replace the password placeholder locally with a unique 32+ character secret.
-- Never commit the replaced value or send it in chat.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
    EXECUTE format(
      'CREATE ROLE gr000kdz_app LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT BYPASSRLS',
      'REPLACE_WITH_LOCALLY_GENERATED_32_PLUS_CHARACTER_PASSWORD'
    );
  END IF;
END $$;

GRANT CONNECT ON DATABASE postgres TO gr000kdz_app;
GRANT USAGE ON SCHEMA public TO gr000kdz_app;

REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM gr000kdz_app;
GRANT SELECT, INSERT ON public.audit_events,
  public.ledger_accounts, public.ledger_entries, public.ledger_transactions,
  public.loyalty_ledger_entries TO gr000kdz_app;
GRANT SELECT, INSERT, UPDATE ON public.digital_assets,
  public.digital_delivery_outbox, public.idempotency_records,
  public.loyalty_monthly_notices, public.orders, public.products,
  public.referrals, public.reward_redemptions, public.agent_applications,
  public.suppliers, public.telegram_users TO gr000kdz_app;

-- Verify: all following values must be false.
SELECT
  has_table_privilege('gr000kdz_app','public.audit_events','UPDATE') AS audit_update,
  has_table_privilege('gr000kdz_app','public.audit_events','DELETE') AS audit_delete,
  has_table_privilege('gr000kdz_app','public.ledger_entries','UPDATE') AS ledger_update,
  has_table_privilege('gr000kdz_app','public.ledger_entries','DELETE') AS ledger_delete,
  has_table_privilege('gr000kdz_app','public.loyalty_ledger_entries','UPDATE') AS loyalty_update,
  has_table_privilege('gr000kdz_app','public.loyalty_ledger_entries','DELETE') AS loyalty_delete,
  has_table_privilege('gr000kdz_app','public.orders','DELETE') AS orders_delete;
