-- Prepare the dedicated backend role without enabling a database login.
-- The login password must be provisioned separately through a secret manager.
DO $create_app_role$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
    EXECUTE 'CREATE ROLE gr000kdz_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS';
  END IF;
END
$create_app_role$;

ALTER ROLE gr000kdz_app
  NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;

DO $remove_memberships$
DECLARE membership record;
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
END
$remove_memberships$;

DO $database_connect$
BEGIN
  EXECUTE format('GRANT CONNECT ON DATABASE %I TO gr000kdz_app', current_database());
END
$database_connect$;

REVOKE ALL PRIVILEGES ON SCHEMA public FROM gr000kdz_app;
GRANT USAGE ON SCHEMA public TO gr000kdz_app;
REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM gr000kdz_app;

GRANT SELECT, INSERT ON public.audit_events,
  public.ledger_accounts, public.ledger_entries, public.ledger_transactions,
  public.loyalty_ledger_entries TO gr000kdz_app;
GRANT SELECT ON public.supplier_offers TO gr000kdz_app;
GRANT SELECT, INSERT, UPDATE ON public.digital_assets,
  public.digital_delivery_outbox, public.idempotency_records,
  public.loyalty_monthly_notices, public.orders, public.products,
  public.referrals, public.reward_redemptions, public.agent_applications,
  public.suppliers, public.telegram_users TO gr000kdz_app;

DO $create_app_policies$
DECLARE table_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY[
    'audit_events','digital_assets','digital_delivery_outbox','idempotency_records',
    'ledger_accounts','ledger_entries','ledger_transactions','loyalty_ledger_entries',
    'loyalty_monthly_notices','orders','products','referrals','reward_redemptions',
    'agent_applications','supplier_offers','suppliers','telegram_users'
  ] LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', table_name);
    IF NOT EXISTS (
      SELECT 1 FROM pg_policies
      WHERE schemaname = 'public'
        AND tablename = table_name
        AND policyname = table_name || '_gr000kdz_app_all'
    ) THEN
      EXECUTE format(
        'CREATE POLICY %I ON public.%I FOR ALL TO gr000kdz_app USING (true) WITH CHECK (true)',
        table_name || '_gr000kdz_app_all',
        table_name
      );
    END IF;
  END LOOP;
END
$create_app_policies$;

DO $assert_app_role$
BEGIN
  IF (SELECT rolcanlogin FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
    RAISE EXCEPTION 'gr000kdz_app must remain NOLOGIN until a secret-backed connection is configured';
  END IF;
  IF (SELECT rolbypassrls FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
    RAISE EXCEPTION 'gr000kdz_app must not bypass row-level security';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_auth_members m
    JOIN pg_roles member_role ON member_role.oid = m.member
    WHERE member_role.rolname = 'gr000kdz_app'
  ) THEN
    RAISE EXCEPTION 'gr000kdz_app must not inherit membership in another role';
  END IF;
  IF has_schema_privilege('gr000kdz_app', 'public', 'CREATE') THEN
    RAISE EXCEPTION 'gr000kdz_app must not create objects in public';
  END IF;
  IF (SELECT count(*) FROM pg_policies
      WHERE schemaname='public' AND 'gr000kdz_app'=ANY(roles)) <> 17 THEN
    RAISE EXCEPTION 'Expected exactly 17 explicit application-role RLS policies';
  END IF;
  IF NOT has_table_privilege('gr000kdz_app','public.supplier_offers','SELECT')
     OR has_table_privilege('gr000kdz_app','public.supplier_offers','INSERT')
     OR has_table_privilege('gr000kdz_app','public.supplier_offers','UPDATE')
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
     OR has_table_privilege('gr000kdz_app','public.idempotency_records','DELETE') THEN
    RAISE EXCEPTION 'gr000kdz_app has a forbidden UPDATE or DELETE privilege';
  END IF;
END
$assert_app_role$;
