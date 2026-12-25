# GR000KdZ Global Marketplace

Modular marketplace foundation for digital and physical commerce under GR000KdZ.

## Status (honest)

This repository is the **platform core**, not a fully launched public storefront with live payments.

- FastAPI modular monolith + Telegram bot (aiogram)
- PostgreSQL / Supabase schema applied for products, suppliers, orders, ledger, audit, digital assets
- Profit engine + weighted supplier scoring
- Digital Product Factory with quality/rights publish gates
- Payments and shipping endpoints remain **501** until authorized provider integration
- Cloudflare account is linked; Workers/Pages/Zones not yet provisioned
- Shoprocket shop exists but is **not live**

## Quick start

```bash
cp .env.example .env
docker compose up --build
```

API: `http://localhost:8000`  
Health: `http://localhost:8000/health`  
OpenAPI: `http://localhost:8000/docs`

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
pytest -q
ruff check .
```

## Security

Use external secrets managers. Never commit live payment keys or bot tokens. See `docs/SECURITY.md`.
