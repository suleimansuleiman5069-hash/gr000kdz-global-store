-- Covering indexes for the new loyalty and digital-delivery foreign keys.
CREATE INDEX IF NOT EXISTS ix_digital_delivery_telegram_id
  ON public.digital_delivery_outbox(telegram_id);
CREATE INDEX IF NOT EXISTS ix_referrals_first_purchase_order_id
  ON public.referrals(first_purchase_order_id)
  WHERE first_purchase_order_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_reward_redemptions_order_id
  ON public.reward_redemptions(order_id)
  WHERE order_id IS NOT NULL;
