DO $test$
DECLARE
  table_name text;
  expected_tables text[] := ARRAY['promo_campaigns','promo_codes','promo_redemptions'];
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
    IF NOT EXISTS (
      SELECT 1 FROM pg_policies
      WHERE schemaname = 'public' AND tablename = table_name
        AND policyname = 'promo_app_access' AND 'gr000kdz_app' = ANY(roles)
    ) THEN
      RAISE EXCEPTION 'Application RLS policy is missing on public.%', table_name;
    END IF;
    IF NOT has_table_privilege('gr000kdz_app', format('public.%I', table_name), 'SELECT')
       OR NOT has_table_privilege('gr000kdz_app', format('public.%I', table_name), 'INSERT')
       OR NOT has_table_privilege('gr000kdz_app', format('public.%I', table_name), 'UPDATE')
       OR has_table_privilege('gr000kdz_app', format('public.%I', table_name), 'DELETE') THEN
      RAISE EXCEPTION 'Application role has invalid privileges on public.%', table_name;
    END IF;
  END LOOP;
END;
$test$;
