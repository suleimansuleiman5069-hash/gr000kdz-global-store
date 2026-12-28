-- Harden trigger functions against mutable search_path resolution.
BEGIN;
ALTER FUNCTION public.reject_admin_audit_mutation() SET search_path = pg_catalog;
ALTER FUNCTION public.reject_admin_approval_payload_mutation() SET search_path = pg_catalog;
COMMIT;
