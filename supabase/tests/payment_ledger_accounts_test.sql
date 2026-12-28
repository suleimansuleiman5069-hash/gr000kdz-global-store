DO $test$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM public.ledger_accounts
    WHERE account_code = 'ASSET:PAYMENT_CLEARING:NOWPAYMENTS'
      AND account_type = 'asset' AND normal_balance = 'debit'
  ) THEN RAISE EXCEPTION 'NOWPayments clearing ledger account is missing'; END IF;
  IF NOT EXISTS (
    SELECT 1 FROM public.ledger_accounts
    WHERE account_code = 'LIABILITY:ORDERS:UNFULFILLED'
      AND account_type = 'liability' AND normal_balance = 'credit'
  ) THEN RAISE EXCEPTION 'Unfulfilled orders liability account is missing'; END IF;
  IF NOT EXISTS (
    SELECT 1 FROM public.ledger_accounts
    WHERE account_code = 'REVENUE:SALES'
      AND account_type = 'revenue' AND normal_balance = 'credit'
  ) THEN RAISE EXCEPTION 'Sales revenue account is missing'; END IF;
END;
$test$;
