# Operations — GR000KdZ Global Marketplace

## Current reality (2026-12-25)

- GitHub: `suleimansuleiman5069-hash/gr000kdz-global-store`
- Supabase project: `ejavyfmrtowqeasvlqca` — core tables created (products, suppliers, orders, ledger, audit, digital_assets)
- Cloudflare account connected — **no Workers / Pages / Zones configured yet**
- Shoprocket store `str_035FDtRogw9drWQ3JpmUaq` exists and is **not live**
- Payments and shipping endpoints intentionally return **501**
- Telegram bot code supports `/start`, `/catalog`, `/status`, `/support` — requires `TELEGRAM_BOT_TOKEN`

## Health endpoints

- `GET /health` — liveness
- `GET /ready` — readiness (payments/shipping flagged disabled)

## Local run

```bash
cp .env.example .env
# set DATABASE_URL to Supabase connection string (asyncpg)
# set TELEGRAM_BOT_TOKEN only for bot process
docker compose up --build
```

## Production gates before public launch

1. Payment provider authorized and verified (no fake live mode)
2. Cloudflare Worker or Pages deployment with secrets via platform vault
3. Domain + DNS + SSL
4. Full journey tests: catalog → order → payment verify → fulfillment path
5. Backup + restore drill documented

## Forbidden without explicit authorization

- Live payment capture / payouts / refunds execution
- Changing ledger balances outside balanced double-entry helpers
- Publishing internal company infrastructure as sellable products
