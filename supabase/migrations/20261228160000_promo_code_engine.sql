-- GR000KdZ Promo Campaign and Code Engine schema.
BEGIN;

CREATE TABLE public.promo_campaigns (
  id uuid PRIMARY KEY,
  name varchar(128) NOT NULL,
  description text,
  status varchar(16) NOT NULL DEFAULT 'draft',
  starts_at timestamptz NOT NULL,
  ends_at timestamptz NOT NULL,
  created_by uuid NOT NULL REFERENCES public.admin_users(id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT promo_campaign_status_ck CHECK (status IN ('draft','active','paused','completed')),
  CONSTRAINT promo_campaign_dates_ck CHECK (starts_at < ends_at)
);
CREATE INDEX ix_promo_campaign_status_dates ON public.promo_campaigns(status, starts_at, ends_at);

CREATE TABLE public.promo_codes (
  id uuid PRIMARY KEY,
  code varchar(32) NOT NULL UNIQUE,
  campaign_id uuid REFERENCES public.promo_campaigns(id) ON DELETE SET NULL,
  discount_type varchar(8) NOT NULL,
  discount_value bigint NOT NULL,
  currency varchar(3) NOT NULL DEFAULT 'USD',
  min_order_minor bigint NOT NULL DEFAULT 0,
  max_discount_minor bigint,
  max_total_uses integer,
  max_uses_per_user integer NOT NULL DEFAULT 1,
  starts_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL,
  status varchar(16) NOT NULL DEFAULT 'draft',
  scope jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_by uuid NOT NULL REFERENCES public.admin_users(id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT promo_code_format_ck CHECK (code ~ '^[A-Z0-9_-]{4,32}$'),
  CONSTRAINT promo_discount_type_ck CHECK (discount_type IN ('percent','fixed')),
  CONSTRAINT promo_discount_value_ck CHECK (
    (discount_type = 'percent' AND discount_value BETWEEN 1 AND 10000)
    OR (discount_type = 'fixed' AND discount_value > 0)
  ),
  CONSTRAINT promo_currency_ck CHECK (currency ~ '^[A-Z]{3}$'),
  CONSTRAINT promo_min_order_ck CHECK (min_order_minor >= 0),
  CONSTRAINT promo_max_discount_ck CHECK (max_discount_minor IS NULL OR max_discount_minor > 0),
  CONSTRAINT promo_total_uses_ck CHECK (max_total_uses IS NULL OR max_total_uses > 0),
  CONSTRAINT promo_user_uses_ck CHECK (max_uses_per_user > 0),
  CONSTRAINT promo_code_dates_ck CHECK (starts_at < expires_at),
  CONSTRAINT promo_code_status_ck CHECK (status IN ('draft','active','paused','expired'))
);
CREATE INDEX ix_promo_codes_status_expiry ON public.promo_codes(status, expires_at);
CREATE INDEX ix_promo_codes_campaign ON public.promo_codes(campaign_id);

CREATE TABLE public.promo_redemptions (
  id uuid PRIMARY KEY,
  promo_code_id uuid NOT NULL REFERENCES public.promo_codes(id) ON DELETE RESTRICT,
  order_id uuid NOT NULL REFERENCES public.orders(id) ON DELETE RESTRICT,
  telegram_id bigint NOT NULL REFERENCES public.telegram_users(telegram_id) ON DELETE RESTRICT,
  idempotency_key varchar(255) NOT NULL UNIQUE,
  status varchar(16) NOT NULL DEFAULT 'reserved',
  discount_minor bigint NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  consumed_at timestamptz,
  CONSTRAINT uq_promo_redemption_code_order UNIQUE (promo_code_id, order_id),
  CONSTRAINT promo_redemption_status_ck CHECK (status IN ('reserved','consumed','released','refunded')),
  CONSTRAINT promo_redemption_discount_ck CHECK (discount_minor >= 0)
);
CREATE INDEX ix_promo_redemptions_code_status ON public.promo_redemptions(promo_code_id, status);
CREATE INDEX ix_promo_redemptions_user_code_status ON public.promo_redemptions(telegram_id, promo_code_id, status);

DO $promo$
DECLARE
  table_name text;
  db_role text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY['promo_campaigns','promo_codes','promo_redemptions'] LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', table_name);
    EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC', table_name);
    FOREACH db_role IN ARRAY ARRAY['anon','authenticated','service_role','gr000kdz_app'] LOOP
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = db_role) THEN
        EXECUTE format('REVOKE ALL ON TABLE public.%I FROM %I', table_name, db_role);
      END IF;
    END LOOP;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
      EXECUTE format('CREATE POLICY promo_app_access ON public.%I FOR ALL TO gr000kdz_app USING (true) WITH CHECK (true)', table_name);
    END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
    GRANT SELECT, INSERT, UPDATE ON public.promo_campaigns, public.promo_codes, public.promo_redemptions TO gr000kdz_app;
  END IF;
END;
$promo$;

COMMIT;
