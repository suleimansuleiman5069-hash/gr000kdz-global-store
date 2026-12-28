DO $test$
DECLARE
  expected_tables text[] := ARRAY[
    'admin_roles', 'admin_permissions', 'admin_role_permissions', 'admin_users',
    'admin_user_roles', 'admin_user_permission_overrides', 'admin_user_attributes', 'admin_sessions',
    'admin_invitations', 'admin_approval_requests', 'admin_approval_votes',
    'admin_audit_logs', 'admin_auth_attempts', 'admin_telegram_updates'
  ];
  table_name text;
  rls_count integer;
  policy_count integer;
BEGIN
  FOREACH table_name IN ARRAY expected_tables LOOP
    IF NOT EXISTS (
      SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
      WHERE n.nspname = 'public' AND c.relname = table_name AND c.relrowsecurity
    ) THEN
      RAISE EXCEPTION 'RLS is not enabled on public.%', table_name;
    END IF;
    IF has_table_privilege('anon', format('public.%I', table_name), 'SELECT')
       OR has_table_privilege('authenticated', format('public.%I', table_name), 'SELECT')
       OR has_table_privilege('service_role', format('public.%I', table_name), 'SELECT') THEN
      RAISE EXCEPTION 'A client/API role can read public.%', table_name;
    END IF;
  END LOOP;

  SELECT count(*) INTO rls_count
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = 'public' AND c.relname = ANY(expected_tables) AND c.relrowsecurity;
  IF rls_count <> 14 THEN
    RAISE EXCEPTION 'Expected RLS on 14 admin tables, found %', rls_count;
  END IF;

  SELECT count(*) INTO policy_count
  FROM pg_policies
  WHERE schemaname = 'public' AND tablename = ANY(expected_tables)
    AND policyname = 'admin_app_access' AND 'gr000kdz_app' = ANY(roles);
  IF policy_count <> 14 THEN
    RAISE EXCEPTION 'Expected 14 application-role policies, found %', policy_count;
  END IF;

  IF NOT has_table_privilege('gr000kdz_app', 'public.admin_users', 'SELECT')
     OR NOT has_table_privilege('gr000kdz_app', 'public.admin_users', 'INSERT')
     OR NOT has_table_privilege('gr000kdz_app', 'public.admin_users', 'UPDATE') THEN
    RAISE EXCEPTION 'Application role is missing required admin_users privileges';
  END IF;
  IF has_table_privilege('gr000kdz_app', 'public.admin_audit_logs', 'UPDATE')
     OR has_table_privilege('gr000kdz_app', 'public.admin_audit_logs', 'DELETE') THEN
    RAISE EXCEPTION 'Application role can mutate append-only admin audit logs';
  END IF;
  IF NOT has_table_privilege('gr000kdz_app', 'public.admin_audit_logs', 'SELECT')
     OR NOT has_table_privilege('gr000kdz_app', 'public.admin_audit_logs', 'INSERT') THEN
    RAISE EXCEPTION 'Application role is missing audit read/append privileges';
  END IF;
  IF (SELECT count(*) FROM public.admin_roles WHERE is_system) <> 4 THEN
    RAISE EXCEPTION 'Expected four seeded system administrator roles';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_trigger
    WHERE tgname = 'admin_audit_logs_immutable' AND NOT tgisinternal
  ) THEN
    RAISE EXCEPTION 'Append-only audit trigger is missing';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_trigger
    WHERE tgname = 'admin_approval_payload_immutable' AND NOT tgisinternal
  ) THEN
    RAISE EXCEPTION 'Immutable approval payload trigger is missing';
  END IF;
END;
$test$;
