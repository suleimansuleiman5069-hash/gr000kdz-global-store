-- Cover the ledger account foreign key for balanced journal lookups and account restrictions.
CREATE INDEX IF NOT EXISTS ix_ledger_entries_account_code
  ON public.ledger_entries(account_code);
