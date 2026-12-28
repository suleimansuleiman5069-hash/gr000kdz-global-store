DO $test$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND c.relname = 'integration_provider_config_versions' AND c.relrowsecurity
  ) THEN RAISE EXCEPTION 'Provider configuration version history RLS is missing'; END IF;
  IF NOT has_table_privilege('gr000kdz_app','public.integration_provider_config_versions','SELECT')
     OR NOT has_table_privilege('gr000kdz_app','public.integration_provider_config_versions','INSERT')
     OR has_table_privilege('gr000kdz_app','public.integration_provider_config_versions','UPDATE')
     OR has_table_privilege('gr000kdz_app','public.integration_provider_config_versions','DELETE') THEN
    RAISE EXCEPTION 'Provider configuration history must be append-only';
  END IF;
END;
$test$;
