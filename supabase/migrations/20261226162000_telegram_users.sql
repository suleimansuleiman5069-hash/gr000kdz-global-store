-- GR000KdZ Global Store: minimal Telegram identity persistence.
-- Only numeric Telegram ID, public username, and system timestamps are stored.

CREATE TABLE IF NOT EXISTS public.telegram_users (
  telegram_id bigint PRIMARY KEY CHECK (telegram_id > 0),
  username varchar(64),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.telegram_users ENABLE ROW LEVEL SECURITY;
REVOKE ALL PRIVILEGES ON TABLE public.telegram_users FROM PUBLIC;

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.telegram_users FROM anon';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.telegram_users FROM authenticated';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
    EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.telegram_users FROM service_role';
    EXECUTE 'GRANT SELECT, INSERT, UPDATE ON TABLE public.telegram_users TO service_role';
  END IF;
END $$;
