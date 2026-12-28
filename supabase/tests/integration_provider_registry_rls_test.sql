DO $test$
DECLARE table_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY['integration_providers','integration_secrets','integration_test_runs'] LOOP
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
        AND policyname = 'integration_app_access' AND 'gr000kdz_app' = ANY(roles)
    ) THEN
      RAISE EXCEPTION 'Application RLS policy is missing on public.%', table_name;
    END IF;
  END LOOP;
  IF NOT has_table_privilege('gr000kdz_app','public.integration_secrets','SELECT')
     OR NOT has_table_privilege('gr000kdz_app','public.integration_secrets','INSERT')
     OR NOT has_table_privilege('gr000kdz_app','public.integration_secrets','UPDATE')
     OR has_table_privilege('gr000kdz_app','public.integration_secrets','DELETE') THEN
    RAISE EXCEPTION 'Integration secret grants are not least-privilege';
  END IF;
  IF has_table_privilege('gr000kdz_app','public.integration_test_runs','UPDATE')
     OR has_table_privilege('gr000kdz_app','public.integration_test_runs','DELETE') THEN
    RAISE EXCEPTION 'Integration test runs must be append-only';
  END IF;
END;
$test$;
