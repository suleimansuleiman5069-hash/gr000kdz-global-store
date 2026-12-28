-- Allow the dedicated application role to manage supplier offers.
-- RLS policy remains the scope boundary; DELETE remains forbidden.
DO $grant_supplier_admin$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
    EXECUTE 'GRANT SELECT, INSERT, UPDATE ON public.supplier_offers TO gr000kdz_app';
    EXECUTE 'REVOKE DELETE ON public.supplier_offers FROM gr000kdz_app';
  END IF;
END;
$grant_supplier_admin$;
