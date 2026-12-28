-- GR000KdZ production application role hardening.
-- Provision gr000kdz_app separately with a unique secret from a secure secret manager.
-- This script intentionally refuses to create a login or assign a password.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
    RAISE EXCEPTION
      'gr000kdz_app must be provisioned first with a unique secret outside this script';
  END IF;
END $$;

-- Normalize an existing role too; never allow the application login to bypass RLS.
ALTER ROLE gr000kdz_app
  WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;

DO $app_role_memberships$
DECLARE
  membership record;
BEGIN
  FOR membership IN
    SELECT granted_role.rolname
    FROM pg_auth_members m
    JOIN pg_roles granted_role ON granted_role.oid = m.roleid
    JOIN pg_roles member_role ON member_role.oid = m.member
    WHERE member_role.rolname = 'gr000kdz_app'
  LOOP
    EXECUTE format('REVOKE %I FROM gr000kdz_app', membership.rolname);
  END LOOP;
END $app_role_memberships$;

DO $grant_app_database_connect$
BEGIN
  EXECUTE format(
    'GRANT CONNECT ON DATABASE %I TO gr000kdz_app',
    current_database()
  );
END $grant_app_database_connect$;
REVOKE ALL PRIVILEGES ON SCHEMA public FROM gr000kdz_app;
GRANT USAGE ON SCHEMA public TO gr000kdz_app;

REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM gr000kdz_app;
GRANT SELECT, INSERT ON public.audit_events,
  public.ledger_accounts, public.ledger_entries, public.ledger_transactions,
  public.loyalty_ledger_entries TO gr000kdz_app;
GRANT SELECT, INSERT, UPDATE ON public.supplier_offers TO gr000kdz_app;
GRANT SELECT, INSERT, UPDATE ON public.digital_assets,
  public.digital_delivery_outbox, public.idempotency_records,
  public.loyalty_monthly_notices, public.orders, public.products,
  public.referrals, public.reward_redemptions, public.agent_applications,
  public.suppliers, public.telegram_users TO gr000kdz_app;
GRANT SELECT ON public.admin_roles, public.admin_permissions, public.admin_role_permissions TO gr000kdz_app;
GRANT SELECT, INSERT, UPDATE ON public.admin_users TO gr000kdz_app;
GRANT SELECT, INSERT, DELETE ON public.admin_user_roles, public.admin_user_permission_overrides TO gr000kdz_app;
GRANT SELECT, INSERT, UPDATE ON public.admin_user_attributes TO gr000kdz_app;
GRANT SELECT, INSERT, UPDATE ON public.admin_sessions, public.admin_invitations, public.admin_approval_requests TO gr000kdz_app;
GRANT SELECT, INSERT ON public.admin_approval_votes, public.admin_audit_logs TO gr000kdz_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.admin_auth_attempts TO gr000kdz_app;
GRANT SELECT, INSERT, UPDATE ON public.admin_telegram_updates TO gr000kdz_app;
GRANT SELECT, INSERT, UPDATE ON public.promo_campaigns, public.promo_codes, public.promo_redemptions TO gr000kdz_app;
GRANT SELECT, INSERT, UPDATE ON public.integration_providers, public.integration_secrets TO gr000kdz_app;
GRANT SELECT, INSERT ON public.integration_test_runs, public.integration_provider_config_versions TO gr000kdz_app;
GRANT SELECT, INSERT, UPDATE ON public.marketing_content_drafts, public.support_tickets, public.notification_deliveries TO gr000kdz_app;
GRANT SELECT, INSERT ON public.support_ticket_messages TO gr000kdz_app;

-- The application is a trusted server-side principal, not a client role.
-- Explicit RLS policies permit only this dedicated backend role; SQL grants above
-- still prevent UPDATE/DELETE on immutable audit and ledger tables.
DO $$
DECLARE
  table_name text;
  policy_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY[
    'audit_events',
    'digital_assets',
    'digital_delivery_outbox',
    'idempotency_records',
    'ledger_accounts',
    'ledger_entries',
    'ledger_transactions',
    'loyalty_ledger_entries',
    'loyalty_monthly_notices',
    'orders',
    'products',
    'referrals',
    'reward_redemptions',
    'agent_applications',
    'supplier_offers',
    'suppliers',
    'telegram_users',
    'admin_roles', 'admin_permissions', 'admin_role_permissions', 'admin_users',
    'admin_user_roles', 'admin_user_permission_overrides', 'admin_user_attributes', 'admin_sessions',
    'admin_invitations', 'admin_approval_requests', 'admin_approval_votes',
    'admin_audit_logs', 'admin_auth_attempts', 'admin_telegram_updates', 'promo_campaigns', 'promo_codes', 'promo_redemptions',
    'integration_providers', 'integration_secrets', 'integration_test_runs', 'integration_provider_config_versions', 'marketing_content_drafts',
    'support_tickets', 'support_ticket_messages', 'notification_deliveries'
  ] LOOP
    policy_name := CASE WHEN table_name LIKE 'admin_%' THEN 'admin_app_access' WHEN table_name LIKE 'promo_%' THEN 'promo_app_access' WHEN table_name LIKE 'integration_%' THEN 'integration_app_access' WHEN table_name LIKE 'marketing_%' THEN 'marketing_app_access' ELSE table_name || '_gr000kdz_app_all' END;
    IF NOT EXISTS (
      SELECT 1
      FROM pg_policies
      WHERE schemaname = 'public'
        AND tablename = table_name
        AND policyname = policy_name
    ) THEN
      EXECUTE format(
        'CREATE POLICY %I ON public.%I FOR ALL TO gr000kdz_app USING (true) WITH CHECK (true)',
        policy_name,
        table_name
      );
    END IF;
  END LOOP;
END $$;

DO $app_role_assertions$
BEGIN
  IF (SELECT rolbypassrls FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
    RAISE EXCEPTION 'gr000kdz_app must not bypass row-level security';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname = 'gr000kdz_app'
      AND (
        rolcanlogin = false
        OR rolsuper
        OR rolcreatedb
        OR rolcreaterole
        OR rolinherit
      )
  ) THEN
    RAISE EXCEPTION 'gr000kdz_app must be a login role without elevated or inherited privileges';
  END IF;

  IF (SELECT rolreplication FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
    RAISE EXCEPTION 'gr000kdz_app must not have replication privileges';
  END IF;

  IF EXISTS (
    SELECT 1
    FROM pg_auth_members m
    JOIN pg_roles member_role ON member_role.oid = m.member
    WHERE member_role.rolname = 'gr000kdz_app'
  ) THEN
    RAISE EXCEPTION 'gr000kdz_app must not inherit membership in other roles';
  END IF;

  IF has_schema_privilege('gr000kdz_app', 'public', 'CREATE') THEN
    RAISE EXCEPTION 'gr000kdz_app must not create objects in the public schema';
  END IF;

  IF EXISTS (
    SELECT 1
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    JOIN pg_roles owner_role ON owner_role.oid = c.relowner
    WHERE n.nspname = 'public'
      AND c.relkind = 'r'
      AND owner_role.rolname = 'gr000kdz_app'
  ) THEN
    RAISE EXCEPTION 'gr000kdz_app must not own application tables or bypass their RLS policies';
  END IF;

  IF (
    SELECT count(*) FROM pg_policies
    WHERE schemaname = 'public' AND 'gr000kdz_app' = ANY(roles)
  ) <> 42 THEN
    RAISE EXCEPTION 'Expected exactly 42 explicit application-role RLS policies';
  END IF;

  IF NOT has_table_privilege('gr000kdz_app','public.supplier_offers','SELECT')
     OR NOT has_table_privilege('gr000kdz_app','public.supplier_offers','INSERT')
     OR NOT has_table_privilege('gr000kdz_app','public.supplier_offers','UPDATE')
     OR has_table_privilege('gr000kdz_app','public.supplier_offers','DELETE')
     OR has_table_privilege('gr000kdz_app','public.audit_events','UPDATE')
     OR has_table_privilege('gr000kdz_app','public.audit_events','DELETE')
     OR has_table_privilege('gr000kdz_app','public.ledger_accounts','UPDATE')
     OR has_table_privilege('gr000kdz_app','public.ledger_accounts','DELETE')
     OR has_table_privilege('gr000kdz_app','public.ledger_entries','UPDATE')
     OR has_table_privilege('gr000kdz_app','public.ledger_entries','DELETE')
     OR has_table_privilege('gr000kdz_app','public.ledger_transactions','UPDATE')
     OR has_table_privilege('gr000kdz_app','public.ledger_transactions','DELETE')
     OR has_table_privilege('gr000kdz_app','public.loyalty_ledger_entries','UPDATE')
     OR has_table_privilege('gr000kdz_app','public.loyalty_ledger_entries','DELETE')
     OR has_table_privilege('gr000kdz_app','public.orders','DELETE')
     OR has_table_privilege('gr000kdz_app','public.products','DELETE')
     OR has_table_privilege('gr000kdz_app','public.digital_assets','DELETE')
     OR has_table_privilege('gr000kdz_app','public.digital_delivery_outbox','DELETE')
     OR has_table_privilege('gr000kdz_app','public.telegram_users','DELETE')
     OR has_table_privilege('gr000kdz_app','public.referrals','DELETE')
     OR has_table_privilege('gr000kdz_app','public.loyalty_monthly_notices','DELETE')
     OR has_table_privilege('gr000kdz_app','public.reward_redemptions','DELETE')
     OR has_table_privilege('gr000kdz_app','public.agent_applications','DELETE')
     OR has_table_privilege('gr000kdz_app','public.idempotency_records','DELETE')
     OR has_table_privilege('gr000kdz_app','public.admin_audit_logs','UPDATE')
     OR has_table_privilege('gr000kdz_app','public.admin_audit_logs','DELETE')
     OR has_table_privilege('gr000kdz_app','public.promo_campaigns','DELETE')
     OR has_table_privilege('gr000kdz_app','public.promo_codes','DELETE')
     OR has_table_privilege('gr000kdz_app','public.promo_redemptions','DELETE') THEN
    RAISE EXCEPTION 'gr000kdz_app has a forbidden UPDATE or DELETE privilege';
  END IF;
END $app_role_assertions$;

-- Verification: bypass_rls must be false, policy_count must be 42,
-- and every privilege flag below must be false.
SELECT
  (SELECT rolbypassrls FROM pg_roles WHERE rolname = 'gr000kdz_app') AS bypass_rls,
  (SELECT count(*) FROM pg_policies
    WHERE schemaname = 'public' AND 'gr000kdz_app' = ANY(roles)) AS policy_count,
  has_table_privilege('gr000kdz_app','public.supplier_offers','SELECT') AS supplier_offers_select,
  has_table_privilege('gr000kdz_app','public.supplier_offers','INSERT') AS supplier_offers_insert,
  has_table_privilege('gr000kdz_app','public.supplier_offers','UPDATE') AS supplier_offers_update,
  has_table_privilege('gr000kdz_app','public.supplier_offers','DELETE') AS supplier_offers_delete,
  has_table_privilege('gr000kdz_app','public.audit_events','UPDATE') AS audit_update,
  has_table_privilege('gr000kdz_app','public.audit_events','DELETE') AS audit_delete,
  has_table_privilege('gr000kdz_app','public.ledger_accounts','UPDATE') AS ledger_accounts_update,
  has_table_privilege('gr000kdz_app','public.ledger_accounts','DELETE') AS ledger_accounts_delete,
  has_table_privilege('gr000kdz_app','public.ledger_entries','UPDATE') AS ledger_update,
  has_table_privilege('gr000kdz_app','public.ledger_entries','DELETE') AS ledger_delete,
  has_table_privilege('gr000kdz_app','public.ledger_transactions','UPDATE') AS ledger_transactions_update,
  has_table_privilege('gr000kdz_app','public.ledger_transactions','DELETE') AS ledger_transactions_delete,
  has_table_privilege('gr000kdz_app','public.loyalty_ledger_entries','UPDATE') AS loyalty_update,
  has_table_privilege('gr000kdz_app','public.loyalty_ledger_entries','DELETE') AS loyalty_delete,
  has_table_privilege('gr000kdz_app','public.orders','DELETE') AS orders_delete,
  has_table_privilege('gr000kdz_app','public.products','DELETE') AS products_delete,
  has_table_privilege('gr000kdz_app','public.digital_assets','DELETE') AS digital_assets_delete,
  has_table_privilege('gr000kdz_app','public.digital_delivery_outbox','DELETE') AS delivery_delete,
  has_table_privilege('gr000kdz_app','public.telegram_users','DELETE') AS telegram_users_delete,
  has_table_privilege('gr000kdz_app','public.referrals','DELETE') AS referrals_delete,
  has_table_privilege('gr000kdz_app','public.loyalty_monthly_notices','DELETE') AS notices_delete,
  has_table_privilege('gr000kdz_app','public.reward_redemptions','DELETE') AS redemptions_delete,
  has_table_privilege('gr000kdz_app','public.agent_applications','DELETE') AS agents_delete,
  has_table_privilege('gr000kdz_app','public.idempotency_records','DELETE') AS idempotency_delete;
