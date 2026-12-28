DO $test$
DECLARE
  definition text;
  rls_enabled boolean;
BEGIN
  SELECT pg_get_constraintdef(oid) INTO definition
  FROM pg_constraint
  WHERE conrelid = 'public.products'::regclass
    AND conname = 'products_type_ck';
  IF definition IS NULL
     OR position('telegram_account' IN definition) = 0
     OR position('mobile_topup' IN definition) = 0
     OR position('binance_service' IN definition) = 0 THEN
    RAISE EXCEPTION 'Expanded product type constraint is missing or incomplete';
  END IF;

  SELECT relrowsecurity INTO rls_enabled
  FROM pg_class WHERE oid = 'public.products'::regclass;
  IF rls_enabled IS DISTINCT FROM TRUE THEN
    RAISE EXCEPTION 'Products RLS must remain enabled';
  END IF;

  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon')
     AND has_table_privilege('anon', 'public.products', 'SELECT') THEN
    RAISE EXCEPTION 'anon must not receive direct product table access';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated')
     AND has_table_privilege('authenticated', 'public.products', 'SELECT') THEN
    RAISE EXCEPTION 'authenticated must not receive direct product table access';
  END IF;
END;
$test$;
