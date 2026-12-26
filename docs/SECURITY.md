# Security Policy

## Principles

- Zero-Trust: never trust client claims of payment or role.
- Least Privilege: separate DB roles; service role only in backend.
- Secrets only in platform secret managers / GitHub Secrets — never in git.
- RLS enabled on core tables in Supabase; backend uses service credentials.
- Payments remain disabled until provider is authorized and verified end-to-end.

## Financial controls

- Ledger journal lines use integer minor units and a single currency per transaction.
- Every line must be one-sided and positive; the complete transaction must balance.
- Ledger posting is restricted by the administrative API guard and requires an idempotency key.
- The posting operation stores ledger rows, idempotency response, and audit event in one database transaction.
- PostgreSQL deferred constraint triggers independently verify balanced transaction groups at commit.
- Posted ledger rows are immutable; corrections must be represented by a new reversing transaction.
- Ledger posting is internal bookkeeping only. It does not authorize or execute money movement, payment capture, refunds, or supplier settlement.
- Refunds and money movement require explicit human authorization.

## Digital Product Factory

- Publish requires `quality_passed` and `rights_cleared`.
- Internal infrastructure keywords blocked from sale.
- Only `original` or `commercially_licensed` content.
