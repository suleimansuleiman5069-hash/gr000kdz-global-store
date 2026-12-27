# GR000KdZ Global Marketplace — Integration Status

| Integration | Current evidence | Status |
|---|---|---|
| GitHub repository | Private repo accessible; main SHA recorded | VERIFIED |
| GitHub Actions | Jobs fail before steps; runner_id=0 | BLOCKED |
| Supabase PostgreSQL | ACTIVE_HEALTHY; PostgreSQL 17.12 | VERIFIED |
| Supabase RLS | 17/17 public tables RLS-enabled; 17 app policies | VERIFIED |
| App DB role | Grants/policies present; NOLOGIN | NOT READY |
| Cloudflare edge Worker | One Worker deployed; workers.dev subdomain | LIMITED |
| Cloudflare Containers | API returns plan-level 401 | BLOCKED |
| Hyperdrive | Config exists; postgres origin identity; no binding on edge Worker | NOT READY |
| Python Worker | Isolated foundation in PR #31; build gate now required | UNDER REVIEW |
| Telegram | Token secret binding exists; webhook not verified | UNVERIFIED |
| Catalog | Source implementation exists; live approved offer path not verified | NOT READY |
| Suppliers | Registry/source implementation exists; live dispatch paused | DISABLED |
| NOWPayments | Source integration exists; production settlement not verified | DISABLED |
| Ledger | Schema and tests exist; production runtime posting not end-to-end verified | NOT READY |
| Digital delivery | Source/outbox exists; external delivery paused | DISABLED |

Do not interpret a configured secret, source file, migration or PR as proof of an active integration.
