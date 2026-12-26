-- Reassert least-privilege ACLs on the production ledger tables.
-- Existing table ACLs may predate the ledger migrations; GRANT alone does not remove them.
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
    EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM service_role';
    EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_entries FROM service_role';
    EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_accounts FROM service_role';
    EXECUTE 'GRANT SELECT, INSERT ON TABLE public.ledger_transactions TO service_role';
    EXECUTE 'GRANT SELECT, INSERT ON TABLE public.ledger_entries TO service_role';
    EXECUTE 'GRANT SELECT, INSERT ON TABLE public.ledger_accounts TO service_role';
  END IF;
END $$;
