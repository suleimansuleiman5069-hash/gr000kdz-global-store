# Security Policy

## Principles

- Zero-Trust: never trust client claims of payment or role
- Least Privilege: separate DB roles; service role only in backend
- Secrets only in platform secret managers / GitHub Secrets — never in git
- RLS enabled on core tables in Supabase; backend uses service credentials
- Payments remain disabled until provider is authorized and verified end-to-end

## Financial controls

- Double-entry ledger helpers reject unbalanced transactions
- Idempotency keys required for order creation paths
- Refunds and money movement require explicit human authorization

## Digital Product Factory

- Publish requires `quality_passed` and `rights_cleared`
- Internal infrastructure keywords blocked from sale
- Only `original` or `commercially_licensed` content
