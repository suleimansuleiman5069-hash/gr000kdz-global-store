# GR000KdZ Global Marketplace — Known Issues

## P0
- GitHub Actions runner provisioning: jobs terminate within seconds with `runner_id=0`, empty runner name and no steps. Re-running the jobs reproduces the failure. No test conclusions can be drawn until a runner executes them.
- Cloudflare Containers API: HTTP 401 explicitly states Containers deployment requires a Workers Paid plan.
- Production database app role `gr000kdz_app` is NOLOGIN. Its least-privilege grants and 17 RLS policies are present; no credential is currently provisioned.
- Hyperdrive `gr000kdz-postgres` uses postgres as origin user and is not bound to the existing edge Worker. Do not bind this configuration to application runtime as-is.
- The existing edge Worker is not a verified application backend; readiness remains fail-closed in the unmerged PR #32.

## P1
- PR #31 Python Worker is a limited foundation; catalog, order, Telegram, supplier, payment and delivery routes are not ported into it.
- PR #33 adds Telegram webhook contract tests but does not register or verify a production webhook.
- Production supplier offers, payment capture/refund posting and customer delivery are not verified end-to-end.

## CI diagnostic
- Latest inspected retry: run `52143362813`, attempt 2. All four required jobs failed with no runner and no steps; deployment was skipped.
- New PR #31 CI runs were queued after tightening the Python Worker dry-run build gate. Their results must be inspected before merge.
