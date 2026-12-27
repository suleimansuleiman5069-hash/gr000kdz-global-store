# GR000KdZ Global Marketplace — Roadmap

## P0 — Production foundation
1. Restore GitHub Actions runner execution; require non-empty job steps and real test evidence.
2. Resolve runner provisioning through account/Actions configuration without weakening checks.
3. Keep `main` protected by required successful checks; branch-protection API read is currently unavailable through the connected integration.
4. Provision a dedicated least-privilege `gr000kdz_app` login through an approved secret-management path; never use postgres.
5. Bind Hyperdrive to the dedicated role and verify connection plus RLS/schema contract.
6. Complete a non-Container Python Worker build and isolated runtime deployment; do not replace the current edge Worker until reviewed.
7. Verify Telegram webhook runtime only after the API endpoint and secrets are approved.

## P1 — Commercial workflow
- Real verified catalog and offer eligibility.
- Idempotent order lifecycle and Order Guardian.
- Supplier health/failover with no supplier details exposed to customers.
- Payment verification, double-entry capture/refund posting and reconciliation in test mode first.
- External dispatch and delivery remain disabled until explicit provider approval and release authorization.

## P2 — Retention and operations
- Loyalty/referrals/VIP integration tests.
- Durable notifications, retry policy and dead-letter visibility.
- Admin dashboard backed only by production data and audited actions.

## P3 — Scale and experience
- Arabic/English and additional locale QA, RTL/LTR.
- Mobile-first UI and accessibility.
- Load, performance, recovery and observability improvements.
