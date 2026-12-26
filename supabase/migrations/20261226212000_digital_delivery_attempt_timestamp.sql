ALTER TABLE public.digital_delivery_outbox
  ADD COLUMN IF NOT EXISTS last_attempt_at timestamptz;
