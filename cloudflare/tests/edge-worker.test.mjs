import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const source = await readFile(new URL("../src/edge-worker.js", import.meta.url), "utf8");
const moduleUrl = `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
const { default: worker } = await import(moduleUrl);

async function request(path, method = "GET") {
  return worker.fetch(new Request(`https://store.example${path}`, { method }), {});
}

test("health is a liveness signal and includes hardening headers", async () => {
  const response = await request("/health");
  assert.equal(response.status, 200);
  assert.equal((await response.json()).status, "ok");
  assert.equal(response.headers.get("cache-control"), "no-store");
  assert.equal(response.headers.get("x-content-type-options"), "nosniff");
});

test("readiness fails closed until application dependencies are deployed", async () => {
  const response = await request("/ready");
  const body = await response.json();
  assert.equal(response.status, 503);
  assert.equal(body.status, "not_ready");
  assert.ok(Object.values(body.checks).every((value) => value === false));
  assert.equal(body.payments, "disabled");
  assert.equal(body.supplier_dispatch, "disabled");
  assert.equal(body.digital_delivery, "disabled");
});

test("payment endpoints remain disabled", async () => {
  for (const path of ["/payments", "/payments/status"]) {
    const response = await request(path);
    const body = await response.json();
    assert.equal(response.status, 200);
    assert.equal(body.payments_enabled, false);
    assert.equal(body.checkout, "disabled");
  }
});

test("catalog never exposes unapproved sellable products", async () => {
  for (const path of ["/catalog", "/products/catalog"]) {
    const response = await request(path);
    const body = await response.json();
    assert.equal(response.status, 200);
    assert.deepEqual(body.products, []);
    assert.equal(body.sellable, false);
  }
});

test("only GET and OPTIONS are accepted", async () => {
  const response = await request("/health", "POST");
  assert.equal(response.status, 405);
  assert.equal((await response.json()).status, "method_not_allowed");
  assert.equal((await request("/health", "OPTIONS")).status, 204);
});

test("unknown paths return 404", async () => {
  const response = await request("/admin");
  assert.equal(response.status, 404);
  assert.equal((await response.json()).status, "not_found");
});
