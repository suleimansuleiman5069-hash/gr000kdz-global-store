DO $test$
DECLARE
  audit_config text[];
  approval_config text[];
BEGIN
  SELECT proconfig INTO audit_config
  FROM pg_proc
  WHERE oid = 'public.reject_admin_audit_mutation()'::regprocedure;
  SELECT proconfig INTO approval_config
  FROM pg_proc
  WHERE oid = 'public.reject_admin_approval_payload_mutation()'::regprocedure;

  IF audit_config IS NULL OR NOT ('search_path=pg_catalog' = ANY(audit_config)) THEN
    RAISE EXCEPTION 'Admin audit trigger function search_path is not pinned';
  END IF;
  IF approval_config IS NULL OR NOT ('search_path=pg_catalog' = ANY(approval_config)) THEN
    RAISE EXCEPTION 'Admin approval trigger function search_path is not pinned';
  END IF;
END;
$test$;
