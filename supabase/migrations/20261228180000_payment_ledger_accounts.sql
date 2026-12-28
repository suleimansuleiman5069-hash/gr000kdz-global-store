-- Seed immutable payment ledger accounts required by the payment adapter.
BEGIN;
DO $accounts$
DECLARE
  account_record record;
  existing ledger_accounts%ROWTYPE;
BEGIN
  FOR account_record IN
    SELECT * FROM (VALUES
      ('ASSET:PAYMENT_CLEARING:NOWPAYMENTS', 'NOWPayments Payment Clearing', 'asset', 'debit'),
      ('LIABILITY:ORDERS:UNFULFILLED', 'Customer Funds - Unfulfilled Orders', 'liability', 'credit'),
      ('REVENUE:SALES', 'Sales Revenue', 'revenue', 'credit')
    ) AS seeded(account_code, account_name, account_type, normal_balance)
  LOOP
    SELECT * INTO existing FROM public.ledger_accounts
      WHERE account_code = account_record.account_code;
    IF FOUND THEN
      IF existing.account_name <> account_record.account_name
         OR existing.account_type <> account_record.account_type
         OR existing.normal_balance <> account_record.normal_balance THEN
        RAISE EXCEPTION 'Ledger account % exists with incompatible definition', account_record.account_code;
      END IF;
    ELSE
      INSERT INTO public.ledger_accounts (account_code, account_name, account_type, normal_balance)
      VALUES (account_record.account_code, account_record.account_name, account_record.account_type, account_record.normal_balance);
    END IF;
  END LOOP;
END;
$accounts$;
COMMIT;
