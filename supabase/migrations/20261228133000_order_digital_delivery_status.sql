-- Extend the existing Supabase orders status constraint for the internal
-- digital-delivery lifecycle. This is a forward-only migration for databases
-- that already applied the original core catalog migration.

ALTER TABLE public.orders
  DROP CONSTRAINT IF EXISTS orders_status_check;

ALTER TABLE public.orders
  ADD CONSTRAINT orders_status_check
  CHECK (
    status IN (
      'CREATED',
      'PRICE_VALIDATED',
      'PAYMENT_PENDING',
      'PAYMENT_CONFIRMED',
      'DIGITAL_DELIVERY_PENDING',
      'SUPPLIER_SUBMITTED',
      'PROCESSING',
      'COMPLETED',
      'FAILED',
      'REFUND_PENDING',
      'REFUNDED'
    )
  );
