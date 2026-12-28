DO $test$
BEGIN
  IF NOT has_table_privilege('gr000kdz_app', 'public.supplier_offers', 'SELECT')
     OR NOT has_table_privilege('gr000kdz_app', 'public.supplier_offers', 'INSERT')
     OR NOT has_table_privilege('gr000kdz_app', 'public.supplier_offers', 'UPDATE')
     OR has_table_privilege('gr000kdz_app', 'public.supplier_offers', 'DELETE') THEN
    RAISE EXCEPTION 'Application role supplier offer privileges must be SELECT/INSERT/UPDATE only';
  END IF;
END;
$test$;
