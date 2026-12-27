export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    let path = url.pathname;
    if (path.length > 1 && path.endsWith("/")) path = path.slice(0, -1);

    const cors = {
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type, X-Admin-Key",
      "Content-Type": "application/json; charset=utf-8",
    };

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: cors });
    }

    if (path === "/health") {
      return Response.json(
        {
          status: "ok",
          service: "gr000kdz-global-marketplace",
          version: "0.4.2",
          edge: "cloudflare",
          deployment: "autonomous-2026-12-27-b",
        },
        { headers: cors },
      );
    }

    if (path === "/ready") {
      return Response.json(
        {
          status: "ready",
          version: "0.4.2",
          payments: "disabled",
          shipping: "disabled",
          supplier_dispatch: "paused",
          digital_delivery: "disabled",
          edge: "cloudflare",
          checks: {
            telegram_token: Boolean(env.TELEGRAM_BOT_TOKEN),
            supabase_url: Boolean(env.SUPABASE_URL || env.DATABASE_URL),
            jwt_signing_key: Boolean(env.JWT_SIGNING_KEY || env.ADMIN_API_KEY),
          },
        },
        { headers: cors },
      );
    }

    if (path === "/payments/status" || path === "/payments") {
      return Response.json(
        {
          status: "disabled",
          checkout: "disabled",
          payments_enabled: false,
          reason:
            "PAYMENTS_ENABLED remains false until provider approval, ledger posting, and explicit release gate",
          version: "0.4.2",
        },
        { headers: cors },
      );
    }

    if (path === "/catalog" || path === "/products/catalog") {
      return Response.json(
        {
          products: [
            {
              sku: "EDU-BINANCE-101",
              title: "Binance Fundamentals: From Zero to Competent",
              product_type: "course",
              status: "draft",
              sellable: false,
              note: "Not for sale until quality, commercial-rights, verified final-price and destination-availability gates pass",
              currency: "USD",
            },
          ],
          suppliers_public: ["TOP_FLEXY", "MUCHENG", "YOUTOGAME", "G2BULK"],
          inventory_model: "zero_inventory_or_digital",
          payments: "disabled",
          version: "0.4.2",
        },
        { headers: cors },
      );
    }

    if (path === "/" || path === "") {
      return Response.json(
        {
          service: "GR000KdZ Global Marketplace",
          version: "0.4.2",
          edge: "cloudflare-workers",
          docs: {
            health: "/health",
            ready: "/ready",
            payments: "/payments/status",
            catalog: "/catalog",
          },
          payments: "disabled",
          shipping: "disabled",
          telegram_channel: "https://t.me/GR000KDZ_GLOBAL_STORE",
          secrets_status: {
            telegram: Boolean(env.TELEGRAM_BOT_TOKEN) ? "configured" : "missing",
            supabase: Boolean(env.SUPABASE_URL || env.DATABASE_URL)
              ? "configured"
              : "missing",
            jwt: Boolean(env.JWT_SIGNING_KEY || env.ADMIN_API_KEY)
              ? "configured"
              : "missing",
          },
        },
        { headers: cors },
      );
    }

    return Response.json(
      {
        status: "not_found",
        detail: "Endpoint not implemented on the edge Worker.",
        path,
        version: "0.4.2",
      },
      { status: 404, headers: cors },
    );
  },
};
