-- GR000KdZ Global Store: index the ledger account-code foreign key.
-- This is an additive performance migration; it does not modify ledger data.
CREATE INDEX IF NOT EXISTS ix_ledger_entries_account_code
  ON public.ledger_entries (account_code);
