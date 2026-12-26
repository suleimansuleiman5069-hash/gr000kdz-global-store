-- GR000KdZ referral, loyalty, VIP and agent schema.
ALTER TABLE public.telegram_users
  ADD COLUMN IF NOT EXISTS referral_code varchar(24),
  ADD COLUMN IF NOT EXISTS referred_by_telegram_id bigint,
  ADD COLUMN IF NOT EXISTS vip_level integer NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS vip_expires_at timestamptz,
  ADD COLUMN IF NOT EXISTS agent_status varchar(16) NOT NULL DEFAULT 'none';

CREATE UNIQUE INDEX IF NOT EXISTS uq_telegram_users_referral_code
  ON public.telegram_users(referral_code) WHERE referral_code IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_telegram_users_referred_by
  ON public.telegram_users(referred_by_telegram_id);
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='fk_telegram_users_referred_by') THEN
    ALTER TABLE public.telegram_users ADD CONSTRAINT fk_telegram_users_referred_by
      FOREIGN KEY (referred_by_telegram_id) REFERENCES public.telegram_users(telegram_id) ON DELETE RESTRICT;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='telegram_users_vip_level_ck') THEN
    ALTER TABLE public.telegram_users ADD CONSTRAINT telegram_users_vip_level_ck CHECK (vip_level BETWEEN 0 AND 3);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='telegram_users_agent_status_ck') THEN
    ALTER TABLE public.telegram_users ADD CONSTRAINT telegram_users_agent_status_ck
      CHECK (agent_status IN ('none','pending','approved','rejected'));
  END IF;
END $$;

ALTER TABLE public.orders DROP CONSTRAINT IF EXISTS orders_guardian_status_ck;
ALTER TABLE public.orders ALTER COLUMN status SET DEFAULT 'CREATED';
ALTER TABLE public.orders ALTER COLUMN payment_status SET DEFAULT 'unpaid';
ALTER TABLE public.orders
  ADD CONSTRAINT orders_guardian_status_ck CHECK (
    status IN (
      'CREATED','PRICE_VALIDATED','PAYMENT_PENDING','PAYMENT_CONFIRMED',
      'DIGITAL_DELIVERY_PENDING','SUPPLIER_SUBMITTED','PROCESSING','COMPLETED',
      'FAILED','REFUND_PENDING','REFUNDED'
    )
  );
ALTER TABLE public.orders DROP CONSTRAINT IF EXISTS orders_payment_status_ck;
ALTER TABLE public.orders
  ADD CONSTRAINT orders_payment_status_ck
  CHECK (payment_status IN ('unpaid','pending','confirmed','failed','refunded'));

CREATE TABLE IF NOT EXISTS public.digital_delivery_outbox (
  id uuid PRIMARY KEY,
  order_id uuid NOT NULL UNIQUE REFERENCES public.orders(id) ON DELETE RESTRICT,
  telegram_id bigint NOT NULL REFERENCES public.telegram_users(telegram_id) ON DELETE RESTRICT,
  status varchar(16) NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','sending','sent','failed')),
  attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  last_error varchar(255),
  created_at timestamptz NOT NULL DEFAULT now(),
  delivered_at timestamptz
);
CREATE INDEX IF NOT EXISTS ix_digital_delivery_status_created
  ON public.digital_delivery_outbox(status,created_at);

CREATE TABLE IF NOT EXISTS public.referrals (
  id uuid PRIMARY KEY,
  referrer_telegram_id bigint NOT NULL REFERENCES public.telegram_users(telegram_id) ON DELETE RESTRICT,
  referred_telegram_id bigint NOT NULL UNIQUE REFERENCES public.telegram_users(telegram_id) ON DELETE RESTRICT,
  referral_code varchar(24) NOT NULL,
  x_follow_verified boolean NOT NULL DEFAULT false,
  x_verification_reference varchar(255),
  facebook_follow_verified boolean NOT NULL DEFAULT false,
  facebook_verification_reference varchar(255),
  first_purchase_order_id uuid REFERENCES public.orders(id) ON DELETE RESTRICT,
  first_purchase_is_wholesale boolean NOT NULL DEFAULT false,
  reward_points integer NOT NULL DEFAULT 0,
  status varchar(16) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','qualified','rejected')),
  qualified_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT referrals_not_self_ck CHECK (referrer_telegram_id <> referred_telegram_id)
);
CREATE INDEX IF NOT EXISTS ix_referrals_referrer_status ON public.referrals(referrer_telegram_id,status);

CREATE TABLE IF NOT EXISTS public.loyalty_ledger_entries (
  id uuid PRIMARY KEY,
  telegram_id bigint NOT NULL REFERENCES public.telegram_users(telegram_id) ON DELETE RESTRICT,
  points_delta integer NOT NULL CHECK (points_delta <> 0),
  cycle_month varchar(7) NOT NULL DEFAULT to_char(now() AT TIME ZONE 'utc', 'YYYY-MM')
    CHECK (cycle_month ~ '^[0-9]{4}-(0[1-9]|1[0-2])  status varchar(16) NOT NULL DEFAULT 'posted' CHECK (status = 'posted'),
  idempotency_key varchar(160) NOT NULL UNIQUE,
  reference_type varchar(32),
  reference_id varchar(128),
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_loyalty_entries_user_created
  ON public.loyalty_ledger_entries(telegram_id,created_at);

CREATE TABLE IF NOT EXISTS public.loyalty_monthly_notices (
  id uuid PRIMARY KEY,
  telegram_id bigint NOT NULL REFERENCES public.telegram_users(telegram_id) ON DELETE RESTRICT,
  cycle_month varchar(7) NOT NULL CHECK (cycle_month ~ '^[0-9]{4}-(0[1-9]|1[0-2])  id uuid PRIMARY KEY,
  telegram_id bigint NOT NULL REFERENCES public.telegram_users(telegram_id) ON DELETE RESTRICT,
  order_id uuid REFERENCES public.orders(id) ON DELETE RESTRICT,
  reward_type varchar(24) NOT NULL CHECK (reward_type IN ('discount','programming_credit','usdt')),
  points integer NOT NULL CHECK (points > 0),
  amount_minor bigint NOT NULL CHECK (amount_minor > 0),
  currency varchar(4) NOT NULL DEFAULT 'USD',
  status varchar(16) NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','approved','rejected','fulfilled','cancelled')),
  idempotency_key varchar(160) NOT NULL UNIQUE,
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  reviewed_at timestamptz
);
CREATE INDEX IF NOT EXISTS ix_reward_redemptions_user_created
  ON public.reward_redemptions(telegram_id,created_at);

CREATE TABLE IF NOT EXISTS public.agent_applications (
  id uuid PRIMARY KEY,
  telegram_id bigint NOT NULL UNIQUE REFERENCES public.telegram_users(telegram_id) ON DELETE RESTRICT,
  application_note text,
  status varchar(16) NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','approved','rejected')),
  created_at timestamptz NOT NULL DEFAULT now(),
  reviewed_at timestamptz
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['referrals','loyalty_ledger_entries','reward_redemptions','agent_applications','digital_delivery_outbox','loyalty_monthly_notices'] LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
    EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM PUBLIC',t);
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN
      EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM anon',t);
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN
      EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM authenticated',t);
    END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='service_role') THEN
    GRANT SELECT,INSERT,UPDATE ON public.referrals,public.reward_redemptions,public.agent_applications,public.digital_delivery_outbox,public.loyalty_monthly_notices TO service_role;
    GRANT SELECT,INSERT ON public.loyalty_ledger_entries TO service_role;
    GRANT SELECT,INSERT,UPDATE ON public.telegram_users TO service_role;
  END IF;
END $$;
),
  entry_type varchar(32) NOT NULL,
  status varchar(16) NOT NULL DEFAULT 'posted' CHECK (status = 'posted'),
  idempotency_key varchar(160) NOT NULL UNIQUE,
  reference_type varchar(32),
  reference_id varchar(128),
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_loyalty_entries_user_created
  ON public.loyalty_ledger_entries(telegram_id,created_at);

CREATE TABLE IF NOT EXISTS public.reward_redemptions (
  id uuid PRIMARY KEY,
  telegram_id bigint NOT NULL REFERENCES public.telegram_users(telegram_id) ON DELETE RESTRICT,
  order_id uuid REFERENCES public.orders(id) ON DELETE RESTRICT,
  reward_type varchar(24) NOT NULL CHECK (reward_type IN ('discount','programming_credit','usdt')),
  points integer NOT NULL CHECK (points > 0),
  amount_minor bigint NOT NULL CHECK (amount_minor > 0),
  currency varchar(4) NOT NULL DEFAULT 'USD',
  status varchar(16) NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','approved','rejected','fulfilled','cancelled')),
  idempotency_key varchar(160) NOT NULL UNIQUE,
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  reviewed_at timestamptz
);
CREATE INDEX IF NOT EXISTS ix_reward_redemptions_user_created
  ON public.reward_redemptions(telegram_id,created_at);

CREATE TABLE IF NOT EXISTS public.agent_applications (
  id uuid PRIMARY KEY,
  telegram_id bigint NOT NULL UNIQUE REFERENCES public.telegram_users(telegram_id) ON DELETE RESTRICT,
  application_note text,
  status varchar(16) NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','approved','rejected')),
  created_at timestamptz NOT NULL DEFAULT now(),
  reviewed_at timestamptz
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['referrals','loyalty_ledger_entries','reward_redemptions','agent_applications','digital_delivery_outbox'] LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
    EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM PUBLIC',t);
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN
      EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM anon',t);
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN
      EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM authenticated',t);
    END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='service_role') THEN
    GRANT SELECT,INSERT,UPDATE ON public.referrals,public.reward_redemptions,public.agent_applications,public.digital_delivery_outbox TO service_role;
    GRANT SELECT,INSERT ON public.loyalty_ledger_entries TO service_role;
    GRANT SELECT,INSERT,UPDATE ON public.telegram_users TO service_role;
  END IF;
END $$;
),
  points_snapshot integer NOT NULL CHECK (points_snapshot > 0),
  status varchar(16) NOT NULL DEFAULT 'sending'
    CHECK (status IN ('sending','sent','failed')),
  last_error varchar(255),
  created_at timestamptz NOT NULL DEFAULT now(),
  sent_at timestamptz,
  UNIQUE (telegram_id, cycle_month)
);

CREATE TABLE IF NOT EXISTS public.reward_redemptions (
  id uuid PRIMARY KEY,
  telegram_id bigint NOT NULL REFERENCES public.telegram_users(telegram_id) ON DELETE RESTRICT,
  order_id uuid REFERENCES public.orders(id) ON DELETE RESTRICT,
  reward_type varchar(24) NOT NULL CHECK (reward_type IN ('discount','programming_credit','usdt')),
  points integer NOT NULL CHECK (points > 0),
  amount_minor bigint NOT NULL CHECK (amount_minor > 0),
  currency varchar(4) NOT NULL DEFAULT 'USD',
  status varchar(16) NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','approved','rejected','fulfilled','cancelled')),
  idempotency_key varchar(160) NOT NULL UNIQUE,
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  reviewed_at timestamptz
);
CREATE INDEX IF NOT EXISTS ix_reward_redemptions_user_created
  ON public.reward_redemptions(telegram_id,created_at);

CREATE TABLE IF NOT EXISTS public.agent_applications (
  id uuid PRIMARY KEY,
  telegram_id bigint NOT NULL UNIQUE REFERENCES public.telegram_users(telegram_id) ON DELETE RESTRICT,
  application_note text,
  status varchar(16) NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','approved','rejected')),
  created_at timestamptz NOT NULL DEFAULT now(),
  reviewed_at timestamptz
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['referrals','loyalty_ledger_entries','reward_redemptions','agent_applications','digital_delivery_outbox'] LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
    EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM PUBLIC',t);
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN
      EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM anon',t);
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN
      EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM authenticated',t);
    END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='service_role') THEN
    GRANT SELECT,INSERT,UPDATE ON public.referrals,public.reward_redemptions,public.agent_applications,public.digital_delivery_outbox TO service_role;
    GRANT SELECT,INSERT ON public.loyalty_ledger_entries TO service_role;
    GRANT SELECT,INSERT,UPDATE ON public.telegram_users TO service_role;
  END IF;
END $$;
),
  entry_type varchar(32) NOT NULL,
  status varchar(16) NOT NULL DEFAULT 'posted' CHECK (status = 'posted'),
  idempotency_key varchar(160) NOT NULL UNIQUE,
  reference_type varchar(32),
  reference_id varchar(128),
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_loyalty_entries_user_created
  ON public.loyalty_ledger_entries(telegram_id,created_at);

CREATE TABLE IF NOT EXISTS public.reward_redemptions (
  id uuid PRIMARY KEY,
  telegram_id bigint NOT NULL REFERENCES public.telegram_users(telegram_id) ON DELETE RESTRICT,
  order_id uuid REFERENCES public.orders(id) ON DELETE RESTRICT,
  reward_type varchar(24) NOT NULL CHECK (reward_type IN ('discount','programming_credit','usdt')),
  points integer NOT NULL CHECK (points > 0),
  amount_minor bigint NOT NULL CHECK (amount_minor > 0),
  currency varchar(4) NOT NULL DEFAULT 'USD',
  status varchar(16) NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','approved','rejected','fulfilled','cancelled')),
  idempotency_key varchar(160) NOT NULL UNIQUE,
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  reviewed_at timestamptz
);
CREATE INDEX IF NOT EXISTS ix_reward_redemptions_user_created
  ON public.reward_redemptions(telegram_id,created_at);

CREATE TABLE IF NOT EXISTS public.agent_applications (
  id uuid PRIMARY KEY,
  telegram_id bigint NOT NULL UNIQUE REFERENCES public.telegram_users(telegram_id) ON DELETE RESTRICT,
  application_note text,
  status varchar(16) NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','approved','rejected')),
  created_at timestamptz NOT NULL DEFAULT now(),
  reviewed_at timestamptz
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['referrals','loyalty_ledger_entries','reward_redemptions','agent_applications','digital_delivery_outbox'] LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
    EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM PUBLIC',t);
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN
      EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM anon',t);
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN
      EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM authenticated',t);
    END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='service_role') THEN
    GRANT SELECT,INSERT,UPDATE ON public.referrals,public.reward_redemptions,public.agent_applications,public.digital_delivery_outbox TO service_role;
    GRANT SELECT,INSERT ON public.loyalty_ledger_entries TO service_role;
    GRANT SELECT,INSERT,UPDATE ON public.telegram_users TO service_role;
  END IF;
END $$;
