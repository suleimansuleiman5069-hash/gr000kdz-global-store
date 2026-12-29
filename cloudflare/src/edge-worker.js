export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    let path = url.pathname;
    if (path.length > 1 && path.endsWith("/")) path = path.slice(0, -1);

    const cors = {
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Methods": "GET, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type",
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
    };

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: cors });
    }

    if (request.method !== "GET") {
      return Response.json({ status: "method_not_allowed" }, { status: 405, headers: cors });
    }

    if (path === "/health") {
      return Response.json(
        {
          status: "ok",
          service: "gr000kdz-global-marketplace-edge",
          version: "0.4.3",
          edge: "cloudflare",
          deployment: "autonomous-2026-12-27-c",
        },
        { headers: cors },
      );
    }

    if (path === "/ready") {
      // This edge-only Worker is not the application backend. Secret presence
      // is not a dependency health check, and must never be reported as ready.
      return Response.json(
        {
          status: "not_ready",
          version: "0.4.3",
          service: "gr000kdz-global-marketplace",
          reason: "application_backend_not_deployed",
          checks: {
            application_backend: false,
            telegram_webhook_runtime: false,
            database_connectivity: false,
            customer_checkout: false,
            supplier_fulfillment: false,
          },
          payments: "disabled",
          supplier_dispatch: "disabled",
          digital_delivery: "disabled",
        },
        { status: 503, headers: cors },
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
          version: "0.4.3",
        },
        { headers: cors },
      );
    }

    if (path === "/catalog" || path === "/products/catalog") {
      return Response.json(
        {
          products: [],
          status: "catalog_unavailable",
          sellable: false,
          reason: "No production-approved and verified sellable offers are configured",
          inventory_model: "zero_inventory_or_digital",
          payments: "disabled",
          version: "0.4.3",
        },
        { headers: cors },
      );
    }

    if (path === "/" || path === "") {
      return Response.json(
        {
          service: "GR000KdZ Global Marketplace",
          version: "0.4.3",
          edge: "cloudflare-workers",
          status: "limited_edge_shell",
          docs: {
            health: "/health",
            ready: "/ready",
            payments: "/payments/status",
            catalog: "/catalog",
          },
          payments: "disabled",
          supplier_dispatch: "disabled",
          digital_delivery: "disabled",
          telegram_channel: "https://t.me/GR000KDZ_GLOBAL_STORE",
        },
        { headers: cors },
      );
    }

    return Response.json(
      {
        status: "not_found",
        detail: "Endpoint not implemented on the edge Worker.",
        path,
        version: "0.4.3",
      },
      { status: 404, headers: cors },
    );
  },
};
