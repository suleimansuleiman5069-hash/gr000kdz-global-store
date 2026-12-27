-- Supports positive monthly point-balance aggregation and expiry-notice batching.
CREATE INDEX IF NOT EXISTS ix_loyalty_entries_cycle_month_telegram_id
  ON public.loyalty_ledger_entries(cycle_month, telegram_id);
