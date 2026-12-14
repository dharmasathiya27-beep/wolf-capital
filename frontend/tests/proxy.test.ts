import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { NextRequest } from "next/server";
import { proxyRequest } from "../lib/proxy";
import { createSession, SESSION_COOKIE } from "../lib/session";

process.env.SESSION_SECRET ??= "test-session-secret-with-at-least-32-characters";

/** Proxied requests require a signed owner session; tests build one with the real signer. */
function signed(url: string, init?: ConstructorParameters<typeof NextRequest>[1]) {
  const request = new NextRequest(url, init);
  request.cookies.set(SESSION_COOKIE, createSession());
  return request;
}

const originalFetch = globalThis.fetch;
const originalToken = process.env.API_TOKEN;
const originalBackend = process.env.BACKEND_URL;
afterEach(() => {
  globalThis.fetch = originalFetch;
  if (originalToken === undefined) delete process.env.API_TOKEN;
  else process.env.API_TOKEN = originalToken;
  if (originalBackend === undefined) delete process.env.BACKEND_URL;
  else process.env.BACKEND_URL = originalBackend;
});

test("only the server sends the API token to the configured backend", async () => {
  process.env.API_TOKEN = "test-server-secret";
  process.env.BACKEND_URL = "http://backend:8000";
  let called = false;
  globalThis.fetch = async (input, options) => {
    called = true;
    assert.equal(String(input), "http://backend:8000/api/assets?q=Microsoft");
    assert.equal(
      new Headers(options?.headers).get("Authorization"),
      "Bearer test-server-secret",
    );
    assert.equal(options?.redirect, "error");
    return Response.json([{ id: "MSFT" }]);
  };
  const response = await proxyRequest(
    signed(
      "http://localhost:3000/api/assets?q=Microsoft&redirect=https://example.com",
    ),
    ["assets"],
  );
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), [{ id: "MSFT" }]);
  assert.equal(response.headers.get("Authorization"), null);
  assert.equal(called, true);
});

test("arbitrary destinations and traversal are rejected before contacting upstream", async () => {
  globalThis.fetch = async () => {
    throw new Error("must not fetch");
  };
  const response = await proxyRequest(
    signed("http://localhost:3000/api/unknown"),
    ["http:", "example.com"],
  );
  assert.equal(response.status, 404);
  const traversal = await proxyRequest(
    signed("http://localhost:3000/api/dashboard"),
    ["..", "dashboard"],
  );
  assert.equal(traversal.status, 404);
});

test("cross-origin mutation is rejected", async () => {
  const response = await proxyRequest(
    signed("http://localhost:3000/api/settings", {
      method: "PATCH",
      headers: {
        origin: "https://untrusted.example",
        "content-type": "application/json",
      },
      body: "{}",
    }),
    ["settings"],
  );
  assert.equal(response.status, 403);
});

test("a missing server token fails clearly without sending an unauthenticated request", async () => {
  delete process.env.API_TOKEN;
  globalThis.fetch = async () => {
    throw new Error("must not fetch");
  };
  const response = await proxyRequest(
    signed("http://localhost:3000/api/dashboard"),
    ["dashboard"],
  );
  assert.equal(response.status, 503);
  assert.match((await response.json()).detail, /token is not configured/);
});

test("provider failure remains a failure, with no silent fixture response", async () => {
  process.env.API_TOKEN = "test";
  globalThis.fetch = async () =>
    Response.json({ detail: "Market provider unavailable." }, { status: 503 });
  const response = await proxyRequest(
    signed(
      "http://localhost:3000/api/assets/MSFT/snapshot?period=1mo",
    ),
    ["assets", "MSFT", "snapshot"],
  );
  assert.equal(response.status, 503);
  assert.equal((await response.json()).detail, "Market provider unavailable.");
});

test("unsupported periods and oversized mutation bodies are rejected", async () => {
  process.env.API_TOKEN = "test";
  globalThis.fetch = async () => {
    throw new Error("must not fetch");
  };
  const period = await proxyRequest(
    signed(
      "http://localhost:3000/api/assets/MSFT/snapshot?period=100y",
    ),
    ["assets", "MSFT", "snapshot"],
  );
  assert.equal(period.status, 400);
  const oversized = await proxyRequest(
    signed("http://localhost:3000/api/settings", {
      method: "PATCH",
      headers: {
        "content-type": "application/json",
        origin: "http://localhost:3000",
      },
      body: JSON.stringify({ text: "x".repeat(17_000) }),
    }),
    ["settings"],
  );
  assert.equal(oversized.status, 413);
});

test("requests without a valid owner session are rejected before contacting upstream", async () => {
  process.env.API_TOKEN = "test";
  globalThis.fetch = async () => {
    throw new Error("must not fetch");
  };
  const response = await proxyRequest(
    new NextRequest("http://localhost:3000/api/dashboard"),
    ["dashboard"],
  );
  assert.equal(response.status, 401);
});

test("plan decisions and alert updates are allowed; unknown alert status is rejected", async () => {
  process.env.API_TOKEN = "test";
  const seen: string[] = [];
  globalThis.fetch = async (input) => {
    seen.push(String(input));
    return Response.json({ ok: true }, { status: 201 });
  };
  const decision = await proxyRequest(
    signed("http://localhost:3000/api/plans/abc/items/abc-0/decision", {
      method: "POST",
      headers: { origin: "http://localhost:3000", "content-type": "application/json" },
      body: JSON.stringify({ decision: "approve" }),
    }),
    ["plans", "abc", "items", "abc-0", "decision"],
  );
  assert.equal(decision.status, 201);
  assert.equal(seen[0], "http://127.0.0.1:8000/api/plans/abc/items/abc-0/decision");
  const badStatus = await proxyRequest(
    signed("http://localhost:3000/api/alerts?status=everything"),
    ["alerts"],
  );
  assert.equal(badStatus.status, 400);
  const notAllowed = await proxyRequest(
    signed("http://localhost:3000/api/plans/abc", { method: "DELETE" }),
    ["plans", "abc"],
  );
  assert.equal(notAllowed.status, 404);
});
