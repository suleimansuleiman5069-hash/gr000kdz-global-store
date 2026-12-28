DO $test$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_class
    WHERE oid = 'public.marketing_content_drafts'::regclass AND relrowsecurity = true
  ) THEN
    RAISE EXCEPTION 'marketing_content_drafts must have RLS enabled';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_policies
    WHERE schemaname = 'public'
      AND tablename = 'marketing_content_drafts'
      AND policyname = 'marketing_app_access'
      AND 'gr000kdz_app' = ANY(roles)
  ) THEN
    RAISE EXCEPTION 'marketing_content_drafts application policy is missing';
  END IF;
END;
$test$;
