DO $test$
DECLARE
  rls_enabled boolean;
  column_count integer;
BEGIN
  SELECT relrowsecurity INTO rls_enabled
  FROM pg_class WHERE oid = 'public.telegram_users'::regclass;
  IF rls_enabled IS DISTINCT FROM TRUE THEN
    RAISE EXCEPTION 'telegram_users RLS must remain enabled';
  END IF;
  SELECT count(*) INTO column_count
  FROM information_schema.columns
  WHERE table_schema='public' AND table_name='telegram_users'
    AND column_name IN ('account_status','suspended_at','suspended_by_admin_id','suspension_reason');
  IF column_count <> 4 THEN
    RAISE EXCEPTION 'Customer account suspension columns are incomplete';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid='public.telegram_users'::regclass
      AND conname='telegram_users_suspension_state_ck'
  ) THEN
    RAISE EXCEPTION 'Customer suspension consistency constraint is missing';
  END IF;
END;
$test$;
