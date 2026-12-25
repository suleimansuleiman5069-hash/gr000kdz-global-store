# GR000KdZ Global Marketplace

## Live public edge

**https://gr000kdz-global-store.gr00okdz.workers.dev**

| Endpoint | Status |
|----------|--------|
| `GET /health` | live |
| `GET /ready` | live |
| `GET /catalog` | live |
| `POST /pricing/calculate` | live |
| `POST /payments/checkout` | **501** (disabled) |
| `POST /shipping/shipments` | **501** (disabled) |

## Status (honest)

- Cloudflare Workers edge is **deployed and smoke-tested**
- Supabase schema + seed data applied
- Full FastAPI monolith is source of truth in this repo (CI green)
- Shoprocket exists but is **not live** for real charges
- Telegram bot requires `TELEGRAM_BOT_TOKEN` to run
- No payment capture without explicit authorization

## Local

```bash
cp .env.example .env
pip install -e ".[dev]"
pytest -q
ruff check .
```

See `docs/DEPLOYMENT.md` and `docs/SECRETS.md`.
