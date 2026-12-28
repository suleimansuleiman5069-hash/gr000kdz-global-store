-- Auditable and reversible customer suspension state.
BEGIN;
ALTER TABLE public.telegram_users
  ADD COLUMN IF NOT EXISTS account_status varchar(16) NOT NULL DEFAULT 'active',
  ADD COLUMN IF NOT EXISTS suspended_at timestamptz,
  ADD COLUMN IF NOT EXISTS suspended_by_admin_id uuid,
  ADD COLUMN IF NOT EXISTS suspension_reason varchar(500);

DO $customer_suspension$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'public.telegram_users'::regclass
      AND conname = 'fk_telegram_users_suspended_by_admin'
  ) THEN
    ALTER TABLE public.telegram_users
      ADD CONSTRAINT fk_telegram_users_suspended_by_admin
      FOREIGN KEY (suspended_by_admin_id)
      REFERENCES public.admin_users(id) ON DELETE RESTRICT;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'public.telegram_users'::regclass
      AND conname = 'telegram_users_account_status_ck'
  ) THEN
    ALTER TABLE public.telegram_users
      ADD CONSTRAINT telegram_users_account_status_ck
      CHECK (account_status IN ('active','suspended'));
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'public.telegram_users'::regclass
      AND conname = 'telegram_users_suspension_state_ck'
  ) THEN
    ALTER TABLE public.telegram_users
      ADD CONSTRAINT telegram_users_suspension_state_ck
      CHECK (
        (account_status = 'active' AND suspended_at IS NULL
          AND suspended_by_admin_id IS NULL AND suspension_reason IS NULL)
        OR
        (account_status = 'suspended' AND suspended_at IS NOT NULL
          AND suspended_by_admin_id IS NOT NULL AND suspension_reason IS NOT NULL
          AND length(trim(suspension_reason)) BETWEEN 3 AND 500)
      );
  END IF;
END;
$customer_suspension$;

CREATE INDEX IF NOT EXISTS ix_telegram_users_account_status_created
  ON public.telegram_users(account_status, created_at);
COMMIT;
