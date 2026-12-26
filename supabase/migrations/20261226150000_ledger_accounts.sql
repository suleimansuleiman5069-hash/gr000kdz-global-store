-- GR000KdZ Global Store: immutable chart of accounts.
-- Apply only through the Supabase migration workflow after reviewing the target project.
-- No accounts are seeded; account definitions must be explicitly approved and registered.

CREATE TABLE IF NOT EXISTS public.ledger_accounts (
  account_code varchar(64) PRIMARY KEY,
  account_name varchar(128) NOT NULL,
  account_type varchar(16) NOT NULL,
  normal_balance varchar(6) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'ledger_accounts_code_format_ck'
      AND conrelid = 'public.ledger_accounts'::regclass
  ) THEN
    ALTER TABLE public.ledger_accounts
      ADD CONSTRAINT ledger_accounts_code_format_ck
      CHECK (account_code ~ '^[A-Za-z0-9][A-Za-z0-9:_-]{1,63}$') NOT VALID;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'ledger_accounts_name_length_ck'
      AND conrelid = 'public.ledger_accounts'::regclass
  ) THEN
    ALTER TABLE public.ledger_accounts
      ADD CONSTRAINT ledger_accounts_name_length_ck
      CHECK (length(btrim(account_name)) BETWEEN 2 AND 128) NOT VALID;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'ledger_accounts_type_ck'
      AND conrelid = 'public.ledger_accounts'::regclass
  ) THEN
    ALTER TABLE public.ledger_accounts
      ADD CONSTRAINT ledger_accounts_type_ck
      CHECK (account_type IN ('asset', 'liability', 'equity', 'revenue', 'expense')) NOT VALID;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'ledger_accounts_normal_balance_ck'
      AND conrelid = 'public.ledger_accounts'::regclass
  ) THEN
    ALTER TABLE public.ledger_accounts
      ADD CONSTRAINT ledger_accounts_normal_balance_ck
      CHECK (normal_balance IN ('debit', 'credit')) NOT VALID;
  END IF;
END $$;

ALTER TABLE public.ledger_accounts
  VALIDATE CONSTRAINT ledger_accounts_code_format_ck;
ALTER TABLE public.ledger_accounts
  VALIDATE CONSTRAINT ledger_accounts_name_length_ck;
ALTER TABLE public.ledger_accounts
  VALIDATE CONSTRAINT ledger_accounts_type_ck;
ALTER TABLE public.ledger_accounts
  VALIDATE CONSTRAINT ledger_accounts_normal_balance_ck;

CREATE INDEX IF NOT EXISTS ix_ledger_accounts_account_type
  ON public.ledger_accounts (account_type);

ALTER TABLE public.ledger_accounts ENABLE ROW LEVEL SECURITY;
REVOKE ALL PRIVILEGES ON TABLE public.ledger_accounts FROM PUBLIC;

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_accounts FROM anon';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_accounts FROM authenticated';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
    EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_accounts FROM service_role';
    EXECUTE 'GRANT SELECT, INSERT ON TABLE public.ledger_accounts TO service_role';
  END IF;
END $$;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'ledger_entries_account_code_fkey'
      AND conrelid = 'public.ledger_entries'::regclass
  ) THEN
    ALTER TABLE public.ledger_entries
      ADD CONSTRAINT ledger_entries_account_code_fkey
      FOREIGN KEY (account_code)
      REFERENCES public.ledger_accounts(account_code)
      NOT VALID;
  END IF;
END $$;

ALTER TABLE public.ledger_entries
  VALIDATE CONSTRAINT ledger_entries_account_code_fkey;

CREATE OR REPLACE FUNCTION public.reject_ledger_account_mutation()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
BEGIN
  RAISE EXCEPTION
    'chart-of-accounts records are immutable; create a new account code instead'
    USING ERRCODE = '55000';
END;
$$;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_trigger
    WHERE tgname = 'ledger_accounts_immutable_trg'
      AND tgrelid = 'public.ledger_accounts'::regclass
  ) THEN
    EXECUTE $cmd$
      CREATE TRIGGER ledger_accounts_immutable_trg
      BEFORE UPDATE OR DELETE ON public.ledger_accounts
      FOR EACH ROW
      EXECUTE FUNCTION public.reject_ledger_account_mutation()
    $cmd$;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_trigger
    WHERE tgname = 'ledger_accounts_no_truncate_trg'
      AND tgrelid = 'public.ledger_accounts'::regclass
  ) THEN
    EXECUTE $cmd$
      CREATE TRIGGER ledger_accounts_no_truncate_trg
      BEFORE TRUNCATE ON public.ledger_accounts
      FOR EACH STATEMENT
      EXECUTE FUNCTION public.reject_ledger_account_mutation()
    $cmd$;
  END IF;
END $$;
