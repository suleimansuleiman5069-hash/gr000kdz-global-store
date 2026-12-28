-- Expand the product type check to match the global marketplace catalog.
BEGIN;
ALTER TABLE public.products
  DROP CONSTRAINT IF EXISTS products_product_type_check;
ALTER TABLE public.products
  DROP CONSTRAINT IF EXISTS products_type_ck;
ALTER TABLE public.products
  ADD CONSTRAINT products_type_ck
  CHECK (product_type IN (
    'digital','physical','service','course','script','guide','telegram_account',
    'game_card','connectivity','mobile_topup','internet_topup','chat_service',
    'binance_service','subscription','software','other'
  ));
COMMIT;
