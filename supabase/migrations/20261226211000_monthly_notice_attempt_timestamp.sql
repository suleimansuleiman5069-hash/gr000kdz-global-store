ALTER TABLE public.loyalty_monthly_notices
  ADD COLUMN IF NOT EXISTS last_attempt_at timestamptz;
