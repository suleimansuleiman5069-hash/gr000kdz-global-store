-- Safe additive hardening. Existing rows were checked before applying this migration.
CREATE INDEX IF NOT EXISTS digital_assets_product_id_idx ON public.digital_assets (product_id);
CREATE INDEX IF NOT EXISTS orders_supplier_id_idx ON public.orders (supplier_id);

REVOKE ALL PRIVILEGES ON TABLE
  public.audit_events, public.digital_assets, public.idempotency_records,
  public.ledger_entries, public.orders, public.products, public.suppliers
FROM anon, authenticated;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'products_nonnegative_price_ck') THEN
    ALTER TABLE public.products ADD CONSTRAINT products_nonnegative_price_ck CHECK (base_price_minor >= 0) NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'products_currency_format_ck') THEN
    ALTER TABLE public.products ADD CONSTRAINT products_currency_format_ck CHECK (currency ~ '^[A-Z]{3}$') NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'orders_nonnegative_amount_ck') THEN
    ALTER TABLE public.orders ADD CONSTRAINT orders_nonnegative_amount_ck CHECK (amount_minor >= 0) NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'orders_currency_format_ck') THEN
    ALTER TABLE public.orders ADD CONSTRAINT orders_currency_format_ck CHECK (currency ~ '^[A-Z]{3}$') NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ledger_nonnegative_amount_ck') THEN
    ALTER TABLE public.ledger_entries ADD CONSTRAINT ledger_nonnegative_amount_ck CHECK (debit_minor >= 0 AND credit_minor >= 0) NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ledger_one_sided_entry_ck') THEN
    ALTER TABLE public.ledger_entries ADD CONSTRAINT ledger_one_sided_entry_ck CHECK (debit_minor = 0 OR credit_minor = 0) NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ledger_currency_format_ck') THEN
    ALTER TABLE public.ledger_entries ADD CONSTRAINT ledger_currency_format_ck CHECK (currency ~ '^[A-Z]{3}$') NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'supplier_scores_range_ck') THEN
    ALTER TABLE public.suppliers ADD CONSTRAINT supplier_scores_range_ck CHECK (
      reliability_score BETWEEN 0 AND 100 AND cost_score BETWEEN 0 AND 100 AND
      speed_score BETWEEN 0 AND 100 AND quality_score BETWEEN 0 AND 100 AND
      coverage_score BETWEEN 0 AND 100
    ) NOT VALID;
  END IF;
END $$;

ALTER TABLE public.products VALIDATE CONSTRAINT products_nonnegative_price_ck;
ALTER TABLE public.products VALIDATE CONSTRAINT products_currency_format_ck;
ALTER TABLE public.orders VALIDATE CONSTRAINT orders_nonnegative_amount_ck;
ALTER TABLE public.orders VALIDATE CONSTRAINT orders_currency_format_ck;
ALTER TABLE public.ledger_entries VALIDATE CONSTRAINT ledger_nonnegative_amount_ck;
ALTER TABLE public.ledger_entries VALIDATE CONSTRAINT ledger_one_sided_entry_ck;
ALTER TABLE public.ledger_entries VALIDATE CONSTRAINT ledger_currency_format_ck;
ALTER TABLE public.suppliers VALIDATE CONSTRAINT supplier_scores_range_ck;
