-- Allow explicit, audited requeue after an operator confirms the Telegram notice was not delivered.
DO $monthly_notice_constraint$
BEGIN
  ALTER TABLE public.loyalty_monthly_notices
    DROP CONSTRAINT IF EXISTS loyalty_notice_status_ck;
  ALTER TABLE public.loyalty_monthly_notices
    DROP CONSTRAINT IF EXISTS loyalty_monthly_notices_status_check;
  ALTER TABLE public.loyalty_monthly_notices
    ADD CONSTRAINT loyalty_notice_status_ck
    CHECK (status IN ('sending','sent','failed','retry_pending'));
END $monthly_notice_constraint$;
