-- GR000KdZ Global Store: persistent immutable double-entry ledger.
-- Apply only through the Supabase migration workflow after reviewing the target project.
-- This migration is additive; it does not post or modify any financial records.

CREATE TABLE IF NOT EXISTS public.ledger_transactions (
  id uuid PRIMARY KEY,
  idempotency_key varchar(80) NOT NULL,
  request_hash varchar(64) NOT NULL,
  description varchar(255),
  currency varchar(3) NOT NULL,
  total_minor bigint NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'ledger_transactions_idempotency_key_key'
      AND conrelid = 'public.ledger_transactions'::regclass
  ) THEN
    ALTER TABLE public.ledger_transactions
      ADD CONSTRAINT ledger_transactions_idempotency_key_key UNIQUE (idempotency_key);
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'ledger_transactions_positive_total_ck'
      AND conrelid = 'public.ledger_transactions'::regclass
  ) THEN
    ALTER TABLE public.ledger_transactions
      ADD CONSTRAINT ledger_transactions_positive_total_ck CHECK (total_minor > 0) NOT VALID;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'ledger_transactions_currency_format_ck'
      AND conrelid = 'public.ledger_transactions'::regclass
  ) THEN
    ALTER TABLE public.ledger_transactions
      ADD CONSTRAINT ledger_transactions_currency_format_ck
      CHECK (currency ~ '^[A-Z]{3}$') NOT VALID;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'ledger_transactions_idempotency_key_hash_ck'
      AND conrelid = 'public.ledger_transactions'::regclass
  ) THEN
    ALTER TABLE public.ledger_transactions
      ADD CONSTRAINT ledger_transactions_idempotency_key_hash_ck
      CHECK (idempotency_key ~ '^ledger:[0-9a-f]{64}$') NOT VALID;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'ledger_transactions_request_hash_format_ck'
      AND conrelid = 'public.ledger_transactions'::regclass
  ) THEN
    ALTER TABLE public.ledger_transactions
      ADD CONSTRAINT ledger_transactions_request_hash_format_ck
      CHECK (request_hash ~ '^[0-9a-f]{64}$') NOT VALID;
  END IF;
END $$;

ALTER TABLE public.ledger_transactions
  VALIDATE CONSTRAINT ledger_transactions_positive_total_ck;
ALTER TABLE public.ledger_transactions
  VALIDATE CONSTRAINT ledger_transactions_currency_format_ck;
ALTER TABLE public.ledger_transactions
  VALIDATE CONSTRAINT ledger_transactions_idempotency_key_hash_ck;
ALTER TABLE public.ledger_transactions
  VALIDATE CONSTRAINT ledger_transactions_request_hash_format_ck;

CREATE INDEX IF NOT EXISTS ix_ledger_transactions_created_at
  ON public.ledger_transactions (created_at);

ALTER TABLE public.ledger_transactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ledger_entries ENABLE ROW LEVEL SECURITY;
REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM PUBLIC;
REVOKE ALL PRIVILEGES ON TABLE public.ledger_entries FROM PUBLIC;

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM anon';
    EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_entries FROM anon';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM authenticated';
    EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_entries FROM authenticated';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
    EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_transactions FROM service_role';
    EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.ledger_entries FROM service_role';
    EXECUTE 'GRANT SELECT, INSERT ON TABLE public.ledger_transactions TO service_role';
    EXECUTE 'GRANT SELECT, INSERT ON TABLE public.ledger_entries TO service_role';
  END IF;
END $$;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'ledger_entries_transaction_id_fkey'
      AND conrelid = 'public.ledger_entries'::regclass
  ) THEN
    ALTER TABLE public.ledger_entries
      ADD CONSTRAINT ledger_entries_transaction_id_fkey
      FOREIGN KEY (transaction_id)
      REFERENCES public.ledger_transactions(id)
      NOT VALID;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'ledger_posting_positive_one_sided_ck'
      AND conrelid = 'public.ledger_entries'::regclass
  ) THEN
    ALTER TABLE public.ledger_entries
      ADD CONSTRAINT ledger_posting_positive_one_sided_ck
      CHECK (
        (debit_minor > 0 AND credit_minor = 0)
        OR (credit_minor > 0 AND debit_minor = 0)
      ) NOT VALID;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'ledger_posting_account_code_ck'
      AND conrelid = 'public.ledger_entries'::regclass
  ) THEN
    ALTER TABLE public.ledger_entries
      ADD CONSTRAINT ledger_posting_account_code_ck
      CHECK (account_code ~ '^[A-Za-z0-9][A-Za-z0-9:_-]{1,63}$') NOT VALID;
  END IF;
END $$;

ALTER TABLE public.ledger_entries
  VALIDATE CONSTRAINT ledger_entries_transaction_id_fkey;
ALTER TABLE public.ledger_entries
  VALIDATE CONSTRAINT ledger_posting_positive_one_sided_ck;
ALTER TABLE public.ledger_entries
  VALIDATE CONSTRAINT ledger_posting_account_code_ck;

CREATE OR REPLACE FUNCTION public.assert_ledger_transaction_balanced()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
DECLARE
  v_transaction_id uuid;
  v_header_currency varchar(3);
  v_header_total bigint;
  v_line_count bigint;
  v_debit numeric;
  v_credit numeric;
  v_currency_count bigint;
  v_entry_currency varchar(3);
BEGIN
  IF TG_TABLE_NAME = 'ledger_transactions' THEN
    v_transaction_id := NEW.id;
  ELSE
    v_transaction_id := NEW.transaction_id;
  END IF;

  SELECT currency, total_minor
    INTO v_header_currency, v_header_total
    FROM public.ledger_transactions
   WHERE id = v_transaction_id;

  IF NOT FOUND THEN
    RAISE EXCEPTION 'ledger transaction header % is missing', v_transaction_id
      USING ERRCODE = '23503';
  END IF;

  SELECT count(*),
         COALESCE(sum(debit_minor), 0),
         COALESCE(sum(credit_minor), 0),
         count(DISTINCT currency),
         min(currency)
    INTO v_line_count, v_debit, v_credit, v_currency_count, v_entry_currency
    FROM public.ledger_entries
   WHERE transaction_id = v_transaction_id;

  IF v_line_count < 2
     OR v_debit <= 0
     OR v_debit <> v_credit
     OR v_debit <> v_header_total
     OR v_currency_count <> 1
     OR v_entry_currency <> v_header_currency THEN
    RAISE EXCEPTION
      'ledger transaction % does not match its balanced header',
      v_transaction_id
      USING ERRCODE = '23514';
  END IF;
  RETURN NULL;
END;
$$;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_trigger
    WHERE tgname = 'ledger_transactions_balanced_header_ct'
      AND tgrelid = 'public.ledger_transactions'::regclass
  ) THEN
    EXECUTE $cmd$
      CREATE CONSTRAINT TRIGGER ledger_transactions_balanced_header_ct
      AFTER INSERT ON public.ledger_transactions
      DEFERRABLE INITIALLY DEFERRED
      FOR EACH ROW
      EXECUTE FUNCTION public.assert_ledger_transaction_balanced()
    $cmd$;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_trigger
    WHERE tgname = 'ledger_entries_balanced_transaction_ct'
      AND tgrelid = 'public.ledger_entries'::regclass
  ) THEN
    EXECUTE $cmd$
      CREATE CONSTRAINT TRIGGER ledger_entries_balanced_transaction_ct
      AFTER INSERT ON public.ledger_entries
      DEFERRABLE INITIALLY DEFERRED
      FOR EACH ROW
      EXECUTE FUNCTION public.assert_ledger_transaction_balanced()
    $cmd$;
  END IF;
END $$;

CREATE OR REPLACE FUNCTION public.reject_ledger_entry_mutation()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
BEGIN
  RAISE EXCEPTION
    'posted ledger transactions and entries are immutable; post a reversing transaction instead'
    USING ERRCODE = '55000';
END;
$$;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_trigger
    WHERE tgname = 'ledger_entries_immutable_trg'
      AND tgrelid = 'public.ledger_entries'::regclass
  ) THEN
    EXECUTE $cmd$
      CREATE TRIGGER ledger_entries_immutable_trg
      BEFORE UPDATE OR DELETE ON public.ledger_entries
      FOR EACH ROW
      EXECUTE FUNCTION public.reject_ledger_entry_mutation()
    $cmd$;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_trigger
    WHERE tgname = 'ledger_transactions_immutable_trg'
      AND tgrelid = 'public.ledger_transactions'::regclass
  ) THEN
    EXECUTE $cmd$
      CREATE TRIGGER ledger_transactions_immutable_trg
      BEFORE UPDATE OR DELETE ON public.ledger_transactions
      FOR EACH ROW
      EXECUTE FUNCTION public.reject_ledger_entry_mutation()
    $cmd$;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_trigger
    WHERE tgname = 'ledger_entries_no_truncate_trg'
      AND tgrelid = 'public.ledger_entries'::regclass
  ) THEN
    EXECUTE $cmd$
      CREATE TRIGGER ledger_entries_no_truncate_trg
      BEFORE TRUNCATE ON public.ledger_entries
      FOR EACH STATEMENT
      EXECUTE FUNCTION public.reject_ledger_entry_mutation()
    $cmd$;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_trigger
    WHERE tgname = 'ledger_transactions_no_truncate_trg'
      AND tgrelid = 'public.ledger_transactions'::regclass
  ) THEN
    EXECUTE $cmd$
      CREATE TRIGGER ledger_transactions_no_truncate_trg
      BEFORE TRUNCATE ON public.ledger_transactions
      FOR EACH STATEMENT
      EXECUTE FUNCTION public.reject_ledger_entry_mutation()
    $cmd$;
  END IF;
END $$;
