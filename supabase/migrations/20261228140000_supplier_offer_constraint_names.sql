-- Normalize supplier-offer constraint names on databases that applied the
-- original registry migration before named constraints were introduced.

ALTER TABLE public.supplier_offers
  DROP CONSTRAINT IF EXISTS supplier_offers_supplier_cost_minor_check,
  DROP CONSTRAINT IF EXISTS supplier_offers_shipping_cost_minor_check,
  DROP CONSTRAINT IF EXISTS supplier_offers_mandatory_fees_minor_check,
  DROP CONSTRAINT IF EXISTS supplier_offers_currency_check,
  DROP CONSTRAINT IF EXISTS supplier_offers_availability_scope_check,
  DROP CONSTRAINT IF EXISTS supplier_offers_lead_time_seconds_check,
  DROP CONSTRAINT IF EXISTS supplier_offers_status_check;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'public.supplier_offers'::regclass
      AND conname = 'supplier_offers_positive_costs_ck'
  ) THEN
    ALTER TABLE public.supplier_offers
      ADD CONSTRAINT supplier_offers_positive_costs_ck
      CHECK (supplier_cost_minor > 0 AND shipping_cost_minor >= 0 AND mandatory_fees_minor >= 0);
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'public.supplier_offers'::regclass
      AND conname = 'supplier_offers_currency_ck'
  ) THEN
    ALTER TABLE public.supplier_offers
      ADD CONSTRAINT supplier_offers_currency_ck CHECK (currency = 'USD');
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'public.supplier_offers'::regclass
      AND conname = 'supplier_offers_availability_scope_ck'
  ) THEN
    ALTER TABLE public.supplier_offers
      ADD CONSTRAINT supplier_offers_availability_scope_ck
      CHECK (availability_scope IN ('worldwide', 'countries'));
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'public.supplier_offers'::regclass
      AND conname = 'supplier_offers_lead_time_seconds_ck'
  ) THEN
    ALTER TABLE public.supplier_offers
      ADD CONSTRAINT supplier_offers_lead_time_seconds_ck
      CHECK (lead_time_seconds IS NULL OR lead_time_seconds >= 0);
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'public.supplier_offers'::regclass
      AND conname = 'supplier_offers_status_ck'
  ) THEN
    ALTER TABLE public.supplier_offers
      ADD CONSTRAINT supplier_offers_status_ck
      CHECK (status IN ('draft', 'verified', 'disabled'));
  END IF;
END $$;
