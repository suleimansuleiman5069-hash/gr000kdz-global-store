-- GR000KdZ Global Store: verified supplier offer registry.
-- Apply only through the approved Supabase migration workflow.
-- Supplier costs and references are internal and must never be exposed in the public catalog.

CREATE TABLE IF NOT EXISTS public.supplier_offers (
  id uuid PRIMARY KEY,
  supplier_id uuid NOT NULL REFERENCES public.suppliers(id) ON DELETE RESTRICT,
  product_id uuid NOT NULL REFERENCES public.products(id) ON DELETE RESTRICT,
  supplier_offer_code varchar(128) NOT NULL,
  supplier_reference varchar(128),
  supplier_cost_minor bigint NOT NULL CHECK (supplier_cost_minor > 0),
  shipping_cost_minor bigint NOT NULL DEFAULT 0 CHECK (shipping_cost_minor >= 0),
  mandatory_fees_minor bigint NOT NULL DEFAULT 0 CHECK (mandatory_fees_minor >= 0),
  currency varchar(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  availability_scope varchar(16) NOT NULL CHECK (availability_scope IN ('worldwide', 'countries')),
  available_countries jsonb NOT NULL DEFAULT '[]'::jsonb,
  excluded_countries jsonb NOT NULL DEFAULT '[]'::jsonb,
  lead_time_seconds integer CHECK (lead_time_seconds IS NULL OR lead_time_seconds >= 0),
  status varchar(16) NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'verified', 'disabled')),
  verification_reference varchar(128),
  verified_at timestamptz,
  expires_at timestamptz,
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uq_supplier_offer_code UNIQUE (supplier_id, supplier_offer_code),
  CONSTRAINT supplier_offers_country_allowlist_ck
    CHECK (jsonb_typeof(available_countries) = 'array' AND jsonb_typeof(excluded_countries) = 'array' AND CASE WHEN availability_scope = 'countries' THEN jsonb_array_length(available_countries) > 0 ELSE TRUE END)
);

CREATE INDEX IF NOT EXISTS ix_supplier_offers_product_status
  ON public.supplier_offers (product_id, status);
CREATE INDEX IF NOT EXISTS ix_supplier_offers_supplier_status
  ON public.supplier_offers (supplier_id, status);

ALTER TABLE public.supplier_offers ENABLE ROW LEVEL SECURITY;
REVOKE ALL PRIVILEGES ON TABLE public.supplier_offers FROM PUBLIC;

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.supplier_offers FROM anon';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.supplier_offers FROM authenticated';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
    EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.supplier_offers FROM service_role';
    EXECUTE 'GRANT SELECT, INSERT, UPDATE ON TABLE public.supplier_offers TO service_role';
  END IF;
END $$;
