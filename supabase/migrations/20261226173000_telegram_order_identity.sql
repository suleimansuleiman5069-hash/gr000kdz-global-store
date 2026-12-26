-- GR000KdZ Global Store: link orders to minimal Telegram identity.
-- Apply only through the approved Supabase migration workflow.
ALTER TABLE public.orders
  ADD COLUMN IF NOT EXISTS telegram_id bigint NULL;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'fk_orders_telegram_id_telegram_users'
      AND conrelid = 'public.orders'::regclass
  ) THEN
    ALTER TABLE public.orders
      ADD CONSTRAINT fk_orders_telegram_id_telegram_users
      FOREIGN KEY (telegram_id)
      REFERENCES public.telegram_users(telegram_id)
      ON DELETE RESTRICT;
  END IF;
END $$;

CREATE INDEX IF NOT EXISTS ix_orders_telegram_id_created_at
  ON public.orders(telegram_id, created_at);

ALTER TABLE public.orders ENABLE ROW LEVEL SECURITY;
REVOKE ALL PRIVILEGES ON TABLE public.orders FROM PUBLIC;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    REVOKE ALL PRIVILEGES ON TABLE public.orders FROM anon;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    REVOKE ALL PRIVILEGES ON TABLE public.orders FROM authenticated;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
    REVOKE ALL PRIVILEGES ON TABLE public.orders FROM service_role;
    GRANT SELECT, INSERT, UPDATE ON TABLE public.orders TO service_role;
  END IF;
END $$;
