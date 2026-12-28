import { DurableObject } from "cloudflare:workers";

interface Env {
  API_CONTAINER: DurableObjectNamespace<ApiContainer>;
  DATABASE_URL?: string;
  ADMIN_API_KEY?: string;
  CORS_ALLOWED_ORIGINS?: string;
  TELEGRAM_BOT_TOKEN?: string;
  TELEGRAM_CHANNEL_USERNAME?: string;
  CHANNEL_PUBLISHING_ENABLED?: string;
  TELEGRAM_WEBHOOK_SECRET?: string;
  TELEGRAM_WEBHOOK_ENABLED?: string;
  ADMIN_TELEGRAM_BOT_TOKEN?: string;
  ADMIN_TELEGRAM_WEBHOOK_SECRET?: string;
  ADMIN_TELEGRAM_WEBHOOK_ENABLED?: string;
  ADMIN_MFA_ENCRYPTION_KEY?: string;
  PROVIDER_SECRET_ENCRYPTION_KEY?: string;
  PUBLIC_API_BASE_URL?: string;
  ADMIN_BOOTSTRAP_TOKEN?: string;
  SCHEDULED_MAINTENANCE_ENABLED?: string;
  PAYMENTS_ENABLED?: string;
  DIGITAL_DELIVERY_ENABLED?: string;
  SUPPLIER_DISPATCH_ENABLED?: string;
  NOWPAYMENTS_API_KEY?: string;
  NOWPAYMENTS_IPN_SECRET?: string;
  NOWPAYMENTS_IPN_CALLBACK_URL?: string;
  NOWPAYMENTS_API_URL?: string;
  PAYMENT_SUCCESS_URL?: string;
  PAYMENT_CANCEL_URL?: string;
}

const PORT = 8000;
const INACTIVITY_TIMEOUT_MS = 10 * 60 * 1000;
const WORKER_ID = "gr000kdz-global-store-api-production";

function validFernetKey(value: string | undefined): value is string {
  return Boolean(value && /^[A-Za-z0-9_-]{43}=$/.test(value));
}

function validPublicApiBase(value: string | undefined): value is string {
  if (!value) return false;
  try {
    const parsed = new URL(value);
    return parsed.protocol === "https:" && Boolean(parsed.hostname) &&
      !parsed.username && !parsed.password && (parsed.pathname === "/" || parsed.pathname === "") &&
      !parsed.search && !parsed.hash;
  } catch {
    return false;
  }
}

function validWebhookSecret(value: string | undefined): value is string {
  return Boolean(value && /^[A-Za-z0-9_-]{32,256}$/.test(value));
}

export class ApiContainer extends DurableObject<Env> {
  private starting: Promise<void> | undefined;

  async fetch(request: Request): Promise<Response> {
    await this.ensureStarted();
    const url = new URL(request.url);
    url.protocol = "http:";
    url.hostname = "container";
    url.port = String(PORT);
    const forwarded = new Request(url, request);
    forwarded.headers.delete("host");
    return this.getContainer().getTcpPort(PORT).fetch(forwarded);
  }

  private getContainer() {
    const container = this.ctx.container;
    if (!container) throw new Error("Production API container binding is unavailable.");
    return container;
  }

  private async ensureStarted(): Promise<void> {
    if (this.getContainer().running) return;
    this.starting ??= this.startAndWaitForReady().finally(() => {
      this.starting = undefined;
    });
    await this.starting;
  }

  private async startAndWaitForReady(): Promise<void> {
    const container = this.getContainer();
    const env = this.env;
    if (!env.DATABASE_URL?.startsWith("postgresql+asyncpg://")) {
      throw new Error("Production PostgreSQL DATABASE_URL is missing or invalid.");
    }
    if (!env.ADMIN_API_KEY || env.ADMIN_API_KEY.length < 32) {
      throw new Error("Production ADMIN_API_KEY is missing or too short.");
    }
    const telegramWebhookEnabled = env.TELEGRAM_WEBHOOK_ENABLED === "true";
    const adminTelegramWebhookEnabled = env.ADMIN_TELEGRAM_WEBHOOK_ENABLED === "true";
    if (telegramWebhookEnabled && (!env.TELEGRAM_BOT_TOKEN || !validWebhookSecret(env.TELEGRAM_WEBHOOK_SECRET))) {
      throw new Error("Telegram bot token and a valid webhook secret are required when the Telegram webhook is enabled.");
    }
    if (adminTelegramWebhookEnabled && (!env.ADMIN_TELEGRAM_BOT_TOKEN || !validWebhookSecret(env.ADMIN_TELEGRAM_WEBHOOK_SECRET) || !env.ADMIN_MFA_ENCRYPTION_KEY || !validFernetKey(env.PROVIDER_SECRET_ENCRYPTION_KEY) || !validPublicApiBase(env.PUBLIC_API_BASE_URL) || !env.ADMIN_BOOTSTRAP_TOKEN || env.ADMIN_BOOTSTRAP_TOKEN.length < 32)) {
      throw new Error("Admin Telegram token, webhook secret, MFA key, provider vault key and one-time bootstrap token are required when the Admin Bot webhook is enabled.");
    }
    if (env.PAYMENTS_ENABLED === "true") {
      if (!env.NOWPAYMENTS_API_KEY || !env.NOWPAYMENTS_IPN_SECRET) {
        throw new Error("NOWPayments API and IPN secrets are required when payments are enabled.");
      }
      if (!env.NOWPAYMENTS_IPN_CALLBACK_URL?.startsWith("https://")) {
        throw new Error("A public HTTPS NOWPayments IPN callback URL is required.");
      }
    }

    if (!container.running) {
      container.start({
        image: container.images.base,
        instance: "lite",
        enableInternet: true,
        env: {
          APP_ENV: "production",
          LOG_LEVEL: "INFO",
          DATABASE_URL: env.DATABASE_URL,
          ADMIN_API_KEY: env.ADMIN_API_KEY,
          CORS_ALLOWED_ORIGINS: env.CORS_ALLOWED_ORIGINS ?? "",
          ...(telegramWebhookEnabled ? {
            TELEGRAM_BOT_TOKEN: env.TELEGRAM_BOT_TOKEN!,
            TELEGRAM_CHANNEL_USERNAME: env.TELEGRAM_CHANNEL_USERNAME ?? "",
            TELEGRAM_WEBHOOK_SECRET: env.TELEGRAM_WEBHOOK_SECRET!,
          } : {}),
          ...(adminTelegramWebhookEnabled ? {
            ADMIN_TELEGRAM_BOT_TOKEN: env.ADMIN_TELEGRAM_BOT_TOKEN!,
            ADMIN_TELEGRAM_WEBHOOK_SECRET: env.ADMIN_TELEGRAM_WEBHOOK_SECRET!,
            ADMIN_MFA_ENCRYPTION_KEY: env.ADMIN_MFA_ENCRYPTION_KEY!,
            PROVIDER_SECRET_ENCRYPTION_KEY: env.PROVIDER_SECRET_ENCRYPTION_KEY!,
            PUBLIC_API_BASE_URL: env.PUBLIC_API_BASE_URL!,
            ADMIN_BOOTSTRAP_TOKEN: env.ADMIN_BOOTSTRAP_TOKEN!,
          } : {}),
          CHANNEL_PUBLISHING_ENABLED: env.CHANNEL_PUBLISHING_ENABLED === "true" ? "true" : "false",
          PAYMENTS_ENABLED: env.PAYMENTS_ENABLED === "true" ? "true" : "false",
          DIGITAL_DELIVERY_ENABLED: env.DIGITAL_DELIVERY_ENABLED === "true" ? "true" : "false",
          SUPPLIER_DISPATCH_ENABLED: env.SUPPLIER_DISPATCH_ENABLED === "true" ? "true" : "false",
          ...(env.NOWPAYMENTS_API_KEY ? { NOWPAYMENTS_API_KEY: env.NOWPAYMENTS_API_KEY } : {}),
          ...(env.NOWPAYMENTS_IPN_SECRET ? { NOWPAYMENTS_IPN_SECRET: env.NOWPAYMENTS_IPN_SECRET } : {}),
          ...(env.NOWPAYMENTS_IPN_CALLBACK_URL ? { NOWPAYMENTS_IPN_CALLBACK_URL: env.NOWPAYMENTS_IPN_CALLBACK_URL } : {}),
          ...(env.NOWPAYMENTS_API_URL ? { NOWPAYMENTS_API_URL: env.NOWPAYMENTS_API_URL } : {}),
          ...(env.PAYMENT_SUCCESS_URL ? { PAYMENT_SUCCESS_URL: env.PAYMENT_SUCCESS_URL } : {}),
          ...(env.PAYMENT_CANCEL_URL ? { PAYMENT_CANCEL_URL: env.PAYMENT_CANCEL_URL } : {}),
        },
      });
    }

    await container.setInactivityTimeout(INACTIVITY_TIMEOUT_MS);
    const port = container.getTcpPort(PORT);
    for (let attempt = 0; attempt < 100; attempt += 1) {
      try {
        const response = await port.fetch("http://container/ready", {
          signal: AbortSignal.timeout(1000),
        });
        await response.body?.cancel();
        if (response.ok) return;
      } catch {
        // Retry cold start and database readiness without exposing runtime details.
      }
      await new Promise((resolve) => setTimeout(resolve, 200));
    }
    throw new Error("Production API container did not become ready.");
  }
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    try {
      const id = env.API_CONTAINER.idFromName(WORKER_ID);
      return await env.API_CONTAINER.get(id).fetch(request);
    } catch {
      return Response.json(
        { status: "unavailable", detail: "Marketplace API is temporarily unavailable." },
        { status: 503 },
      );
    }
  },

  async scheduled(
    _controller: ScheduledController,
    env: Env,
    _ctx: ExecutionContext,
  ): Promise<void> {
    if (env.SCHEDULED_MAINTENANCE_ENABLED !== "true") return;
    if (!env.ADMIN_API_KEY) {
      console.error("Scheduled delivery retry skipped: admin credential is unavailable.");
      return;
    }
    try {
      const id = env.API_CONTAINER.idFromName(WORKER_ID);
      const stub = env.API_CONTAINER.get(id);
      const readiness = await stub.fetch(new Request("http://container/ready"));
      if (!readiness.ok) {
        console.warn("Scheduled marketplace maintenance skipped because API readiness is not satisfied.");
        await readiness.body?.cancel();
        return;
      }
      await readiness.body?.cancel();
      const jobs = [
        "/fulfillment/admin/retry-digital-deliveries",
        "/loyalty/admin/notify-monthly-expiry",
      ];
      for (const path of jobs) {
        const response = await stub.fetch(
          new Request(`http://container${path}`, {
            method: "POST",
            headers: { "X-Admin-Key": env.ADMIN_API_KEY },
          }),
        );
        if (!response.ok) {
          console.error("A scheduled marketplace maintenance job returned a non-success status.");
        }
        await response.body?.cancel();
      }
    } catch {
      console.error("Scheduled digital delivery retry could not reach the API container.");
    }
  },
};
