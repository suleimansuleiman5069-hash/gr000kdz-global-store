# GR000KdZ Global Marketplace — Engineering Decisions

## 2026-12-27 — Fail closed on readiness
Secret presence and Worker deployment are not proof of application readiness. Edge readiness must remain HTTP 503 until backend, Telegram runtime and database connectivity are verified.

## 2026-12-27 — Do not use Containers as the only runtime path
Cloudflare Containers API returned HTTP 401 with a Workers Paid plan requirement. Evaluate Cloudflare Python Workers + FastAPI ASGI + Hyperdrive as a non-Container candidate. This is not permission to replace the production edge Worker without review and tests.

## 2026-12-27 — Dedicated database identity
`gr000kdz_app` remains non-login until a secure credential is provisioned and delivered directly into the approved runtime secret store. Never use postgres or service_role for application traffic.

## 2026-12-27 — Commercial gates remain closed
Payments, checkout, refunds, supplier dispatch, digital delivery and Telegram webhook activation are not enabled by this engineering work. Explicit provider approval and authorization remain mandatory.

## 2026-12-27 — CI must execute, not merely report
A GitHub Actions run with `runner_id=0` and no executed steps is infrastructure failure. It is not a passing test and cannot authorize merge or deployment.
