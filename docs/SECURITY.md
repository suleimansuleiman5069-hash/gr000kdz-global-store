# Security Policy

## Principles

- Zero-Trust: never trust client claims of payment or role.
- Least Privilege: separate DB roles; service role only in backend.
- Secrets only in platform secret managers / GitHub Secrets — never in git.
- RLS enabled on core tables in Supabase; backend uses service credentials.
- Payments remain disabled until provider is authorized and verified end-to-end.

## Financial controls

- Ledger journal lines use integer minor units and a single currency per transaction.
- Every line must reference a registered immutable chart-of-accounts code and contain exactly one positive debit or credit; zero-value and two-sided lines are rejected.
- Each transaction has a unique immutable header containing a hashed idempotency key, request fingerprint, currency, and expected total.
- The header, journal lines, and audit event are committed atomically.
- Repeated idempotency keys return the original transaction only when the request fingerprint matches; changed input returns a conflict.
- Chart-of-accounts codes, types, and normal balances are immutable; no default accounts are seeded without explicit accounting approval.
- PostgreSQL deferred constraint triggers independently verify line count, currency, and equal debit/credit totals against the header at commit.
- Posted ledger headers and entries are immutable, including protection against UPDATE, DELETE, and TRUNCATE. Corrections must use a new reversing transaction.
- Ledger posting is restricted by the administrative API guard. Raw idempotency keys are not stored; only SHA-256 fingerprints are persisted.
- Ledger posting is internal bookkeeping only. It does not authorize or execute money movement, payment capture, refunds, or supplier settlement.
- Refunds and money movement require explicit human authorization.

## Digital Product Factory

- Publish requires `quality_passed` and `rights_cleared`.
- Internal infrastructure keywords blocked from sale.
- Only `original` or `commercially_licensed` content.
