import { NextRequest, NextResponse } from "next/server";
import { sameOriginMutation, SESSION_COOKIE, verifySession } from "./session";

const allowedRoutes: Record<string, RegExp[]> = {
  GET: [
    /^dashboard$/,
    /^assets$/,
    /^assets\/[^/]+\/snapshot$/,
    /^watchlist$/,
    /^settings$/,
    /^goals$/,
    /^securities$/, /^universe\/coverage$/, /^screening$/, /^research$/, /^journal$/,
    /^jobs$/, /^jobs\/[^/]+$/, /^portfolios$/, /^portfolios\/[^/]+\/(transactions|summary)$/,
    /^plans$/, /^plans\/[^/]+$/, /^backtests$/, /^radar$/, /^alerts$/, /^pipeline$/, /^goals\/intelligence$/,
  ],
  POST: [/^watchlist$/, /^goals$/, /^goals\/\d+\/simulate$/, /^jobs$/, /^research$/, /^portfolios$/, /^portfolios\/[^/]+\/transactions$/, /^plans$/, /^plans\/[^/]+\/items\/[^/]+\/decision$/, /^jobs\/[^/]+\/cancel$/, /^brokers\/[a-z0-9]+\/instruments$/],
  PATCH: [/^settings$/, /^goals\/\d+$/, /^alerts\/[^/]+$/],
  DELETE: [/^watchlist\/[^/]+$/, /^goals\/\d+$/],
};

function failure(detail: string, status: number) {
  return NextResponse.json(
    { detail },
    { status, headers: { "Cache-Control": "no-store" } },
  );
}

async function readBody(request: NextRequest): Promise<string> {
  const reader = request.body?.getReader();
  if (!reader) return "";
  const chunks: Uint8Array[] = [];
  let bytes = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    bytes += value.length;
    if (bytes > 16_384) {
      await reader.cancel();
      throw new Error("BODY_TOO_LARGE");
    }
    chunks.push(value);
  }
  return Buffer.concat(chunks).toString("utf-8");
}

/** Keep the backend token on the server and expose only the Phase 1 API surface. */
export async function proxyRequest(request: NextRequest, segments: string[]) {
  const method = request.method;
  if (
    segments.some(
      (segment) =>
        !/^[a-zA-Z0-9._^-]+$/.test(segment) ||
        segment === "." ||
        segment === "..",
    )
  ) {
    return failure("Unknown API endpoint.", 404);
  }
  const path = segments.join("/");
  if (!allowedRoutes[method]?.some((pattern) => pattern.test(path)))
    return failure("Unknown API endpoint.", 404);

  if (!verifySession(request.cookies.get(SESSION_COOKIE)?.value)) return failure("Sign in to access your workspace.", 401);

  if (method !== "GET") {
    if (!sameOriginMutation(request)) {
      return failure(
        "This request must come from the Wolf Capital application.",
        403,
      );
    }
    if (
      method !== "DELETE" &&
      !request.headers.get("content-type")?.includes("application/json")
    ) {
      return failure("Request body must be JSON.", 415);
    }
  }

  const token = process.env.API_TOKEN;
  if (!token?.trim())
    return failure(
      "The application API token is not configured. Check the server environment.",
      503,
    );
  let upstream: URL;
  try {
    upstream = new URL(process.env.BACKEND_URL ?? "http://127.0.0.1:8000");
    if (
      !["http:", "https:"].includes(upstream.protocol) ||
      upstream.username ||
      upstream.password
    )
      throw new Error("Invalid backend");
    upstream.pathname = `/api/${segments.map(encodeURIComponent).join("/")}`;
    upstream.search = "";
    if (path === "assets" || path === "securities") {
      const q = request.nextUrl.searchParams.get("q") ?? "";
      if (q.length > 100) return failure("Search query is too long.", 400);
      upstream.searchParams.set("q", q);
    }
    if (path === "securities") {
      for (const key of ["exchange", "country", "sector", "asset_type", "min_market_cap", "market_cap_currency", "page", "page_size"]) {
        const value = request.nextUrl.searchParams.get(key);
        if (value === null || value === "") continue;
        if (value.length > 100) return failure("Filter is too long.", 400);
        if (["page", "page_size"].includes(key) && (!/^\d+$/.test(value) || Number(value) < 1 || Number(value) > (key === "page_size" ? 100 : 100000))) return failure("Invalid pagination value.", 400);
        if (key === "min_market_cap" && (!/^\d+(\.\d{1,2})?$/.test(value) || Number(value) > 1e18)) return failure("Invalid minimum market capitalisation.", 400);
        upstream.searchParams.set(key, value);
      }
    }
    if (path === "screening") {
      const strategy = request.nextUrl.searchParams.get("strategy") ?? "growth";
      if (!["growth", "wealth_builder", "turnaround", "emerging_growth", "small_cap", "moonshot", "crypto"].includes(strategy)) return failure("Unknown screening strategy.", 400);
      upstream.searchParams.set("strategy", strategy);
    }
    if (path === "alerts") {
      const status = request.nextUrl.searchParams.get("status") ?? "open";
      if (!["open", "acknowledged", "dismissed"].includes(status)) return failure("Unknown alert status.", 400);
      upstream.searchParams.set("status", status);
    }
    if (path === "goals/intelligence") {
      const growth = request.nextUrl.searchParams.get("contribution_growth");
      if (growth !== null) {
        if (!/^(0(\.\d{1,4})?|1(\.0{1,4})?)$/.test(growth)) return failure("Invalid contribution growth.", 400);
        upstream.searchParams.set("contribution_growth", growth);
      }
    }
    if (path.endsWith("/snapshot")) {
      const period = request.nextUrl.searchParams.get("period") ?? "1mo";
      if (!["1mo", "3mo", "6mo", "1y"].includes(period))
        return failure("Unsupported chart period.", 400);
      upstream.searchParams.set("period", period);
    }
  } catch {
    return failure("The backend address is not configured correctly.", 503);
  }

  try {
    const body =
      method === "POST" || method === "PATCH"
        ? await readBody(request)
        : undefined;
    const response = await fetch(upstream, {
      method,
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      ...(body === undefined ? {} : { body }),
      signal: AbortSignal.timeout(60_000),
      cache: "no-store",
      redirect: "error",
    });
    if (response.status === 204) return new NextResponse(null, { status: 204 });
    const contentType = response.headers.get("content-type");
    if (!contentType?.includes("application/json"))
      return failure("The data service returned an unexpected response.", 502);
    const data: unknown = await response.json();
    // Preserve validation/provider errors without copying upstream headers or credentials.
    return NextResponse.json(data, {
      status: response.status,
      headers: { "Cache-Control": "no-store" },
    });
  } catch (error) {
    if (error instanceof Error && error.message === "BODY_TOO_LARGE")
      return failure("Request body exceeds the 16 KB limit.", 413);
    if (
      error instanceof Error &&
      (error.name === "TimeoutError" || error.name === "AbortError")
    )
      return failure("The data service timed out. Please retry.", 504);
    return failure(
      "The data service is unavailable. Check that the backend is running, then retry.",
      502,
    );
  }
}
