-- GR000KdZ Global Store: core catalog, supplier, order and digital asset tables.
-- Apply only through the approved Supabase migration workflow.
-- Public catalog access is served by the backend API; no direct anon/authenticated table grants.

CREATE TABLE IF NOT EXISTS public.products (
  id uuid PRIMARY KEY,
  sku varchar(64) NOT NULL UNIQUE,
  title varchar(255) NOT NULL,
  description text,
  product_type varchar(32) NOT NULL CHECK (product_type IN ('digital','physical','service','course','script','guide','telegram_account','game_card','connectivity','mobile_topup','internet_topup','chat_service','binance_service','subscription','software','other')),
  status varchar(32) NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','review','published','archived')),
  base_price_minor bigint NOT NULL DEFAULT 0 CHECK (base_price_minor >= 0),
  currency varchar(3) NOT NULL DEFAULT 'USD' CHECK (currency ~ '^[A-Z]{3}$'),
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_products_status ON public.products(status);
CREATE INDEX IF NOT EXISTS ix_products_type_status ON public.products(product_type, status);

CREATE TABLE IF NOT EXISTS public.suppliers (
  id uuid PRIMARY KEY,
  supplier_code varchar(64) NOT NULL UNIQUE,
  name varchar(255) NOT NULL,
  settlement_model varchar(32) NOT NULL DEFAULT 'post_sale',
  reliability_score numeric(5,2) NOT NULL DEFAULT 50.0,
  cost_score numeric(5,2) NOT NULL DEFAULT 50.0,
  speed_score numeric(5,2) NOT NULL DEFAULT 50.0,
  quality_score numeric(5,2) NOT NULL DEFAULT 50.0,
  coverage_score numeric(5,2) NOT NULL DEFAULT 50.0,
  active boolean NOT NULL DEFAULT false,
  settlement_terms_documented boolean NOT NULL DEFAULT false,
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT suppliers_score_range_ck CHECK (
    reliability_score BETWEEN 0 AND 100 AND cost_score BETWEEN 0 AND 100
    AND speed_score BETWEEN 0 AND 100 AND quality_score BETWEEN 0 AND 100
    AND coverage_score BETWEEN 0 AND 100
  )
);
CREATE INDEX IF NOT EXISTS ix_suppliers_active ON public.suppliers(active);

CREATE TABLE IF NOT EXISTS public.orders (
  id uuid PRIMARY KEY,
  idempotency_key varchar(255) NOT NULL UNIQUE,
  product_sku varchar(64) NOT NULL REFERENCES public.products(sku) ON DELETE RESTRICT,
  supplier_id uuid REFERENCES public.suppliers(id) ON DELETE RESTRICT,
  destination_country varchar(2) NOT NULL CHECK (destination_country ~ '^[A-Z]{2}$'),
  status varchar(48) NOT NULL DEFAULT 'PAYMENT_PENDING' CHECK (status IN ('CREATED','PRICE_VALIDATED','PAYMENT_PENDING','PAYMENT_CONFIRMED','DIGITAL_DELIVERY_PENDING','SUPPLIER_SUBMITTED','PROCESSING','COMPLETED','FAILED','REFUND_PENDING','REFUNDED')),
  amount_minor bigint NOT NULL DEFAULT 0 CHECK (amount_minor >= 0),
  currency varchar(3) NOT NULL DEFAULT 'USD' CHECK (currency ~ '^[A-Z]{3}$'),
  payment_status varchar(32) NOT NULL DEFAULT 'unpaid' CHECK (payment_status IN ('unpaid','pending','confirmed','failed','refunded')),
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_orders_status_created_at ON public.orders(status, created_at);
CREATE INDEX IF NOT EXISTS ix_orders_destination_country ON public.orders(destination_country);

CREATE TABLE IF NOT EXISTS public.digital_assets (
  id uuid PRIMARY KEY,
  product_id uuid NOT NULL UNIQUE REFERENCES public.products(id) ON DELETE RESTRICT,
  title varchar(255) NOT NULL,
  asset_type varchar(32) NOT NULL,
  storage_path text,
  content_hash varchar(128),
  license_type varchar(64) NOT NULL DEFAULT 'original' CHECK (license_type IN ('original','commercially_licensed')),
  quality_passed boolean NOT NULL DEFAULT false,
  rights_cleared boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_digital_assets_asset_type ON public.digital_assets(asset_type);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['products','suppliers','orders','digital_assets'] LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM PUBLIC', t);
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
      EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM anon', t);
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
      EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM authenticated', t);
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
      EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM service_role', t);
      EXECUTE format('GRANT SELECT, INSERT, UPDATE ON TABLE public.%I TO service_role', t);
    END IF;
  END LOOP;
END $$;
