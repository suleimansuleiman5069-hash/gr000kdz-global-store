import { DurableObject } from "cloudflare:workers";

interface Env {
  API_CONTAINER: DurableObjectNamespace<ApiContainer>;
  STAGING_ACCESS_KEY?: string;
  DATABASE_URL?: string;
  ADMIN_API_KEY?: string;
  CORS_ALLOWED_ORIGINS?: string;
  TELEGRAM_BOT_TOKEN?: string;
  TELEGRAM_WEBHOOK_SECRET?: string;
}

const PORT = 8000;
const INACTIVITY_TIMEOUT_MS = 10 * 60 * 1000;

function constantTimeEqual(left: string, right: string): boolean {
  if (left.length !== right.length) return false;
  let difference = 0;
  for (let index = 0; index < left.length; index += 1) {
    difference |= left.charCodeAt(index) ^ right.charCodeAt(index);
  }
  return difference === 0;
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
    if (!container) {
      throw new Error("Cloudflare Container binding is unavailable.");
    }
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
    const databaseUrl = this.env.DATABASE_URL;
    const adminApiKey = this.env.ADMIN_API_KEY;

    if (!databaseUrl || !databaseUrl.startsWith("postgresql+asyncpg://")) {
      throw new Error("A PostgreSQL asyncpg DATABASE_URL secret is required.");
    }
    if (!adminApiKey || adminApiKey.length < 32) {
      throw new Error("A high-entropy ADMIN_API_KEY secret is required.");
    }

    if (!container.running) {
      container.start({
        image: container.images.base,
        instance: "lite",
        enableInternet: true,
        env: {
          APP_ENV: "staging",
          DATABASE_URL: databaseUrl,
          ADMIN_API_KEY: adminApiKey,
          CORS_ALLOWED_ORIGINS: this.env.CORS_ALLOWED_ORIGINS ?? "",
          ...(this.env.TELEGRAM_BOT_TOKEN
            ? { TELEGRAM_BOT_TOKEN: this.env.TELEGRAM_BOT_TOKEN }
            : {}),
          ...(this.env.TELEGRAM_WEBHOOK_SECRET
            ? { TELEGRAM_WEBHOOK_SECRET: this.env.TELEGRAM_WEBHOOK_SECRET }
            : {}),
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
        // Container startup and database readiness are retried without exposing details.
      }
      await new Promise((resolve) => setTimeout(resolve, 200));
    }

    throw new Error("Marketplace container did not become ready.");
  }
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);
    const isAuthenticatedTelegramWebhook =
      request.method === "POST" && url.pathname === "/webhooks/telegram";
    const expectedKey = env.STAGING_ACCESS_KEY;
    const providedKey = request.headers.get("x-staging-key") ?? "";

    if (!isAuthenticatedTelegramWebhook && (!expectedKey || expectedKey.length < 32)) {
      return Response.json(
        { status: "unavailable", detail: "Staging access is not configured." },
        { status: 503 },
      );
    }
    if (!isAuthenticatedTelegramWebhook && !constantTimeEqual(providedKey, expectedKey ?? "")) {
      return Response.json({ status: "forbidden" }, { status: 403 });
    }

    try {
      const id = env.API_CONTAINER.idFromName("gr000kdz-global-store-api-staging");
      return await env.API_CONTAINER.get(id).fetch(request);
    } catch {
      return Response.json(
        { status: "unavailable", detail: "Marketplace API is temporarily unavailable." },
        { status: 503 },
      );
    }
  },
};
