import { NextRequest, NextResponse } from "next/server";
import { createSession, sameOriginMutation, SESSION_COOKIE, sessionCookieOptions } from "@/lib/session";

export const runtime = "nodejs";
const attempts: number[] = [];

export async function POST(request: NextRequest) {
  if (!sameOriginMutation(request)) return NextResponse.json({ detail: "Invalid request origin." }, { status: 403 });
  const now = Date.now();
  while (attempts.length && attempts[0] < now - 15 * 60_000) attempts.shift();
  if (attempts.length >= 20) return NextResponse.json({ detail: "Too many sign-in attempts. Try again later." }, { status: 429 });
  attempts.push(now);
  const token = process.env.API_TOKEN;
  if (!token?.trim() || !process.env.SESSION_SECRET || process.env.SESSION_SECRET.length < 32) return NextResponse.json({ detail: "Authentication is not configured. Check the server environment." }, { status: 503 });
  try {
    if (Number(request.headers.get("content-length") ?? 0) > 4096) return NextResponse.json({ detail: "Request body is too large." }, { status: 413 });
    const reader = request.body?.getReader();
    const chunks: Uint8Array[] = [];
    let size = 0;
    if (reader) while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.length;
      if (size > 4096) { await reader.cancel(); return NextResponse.json({ detail: "Request body is too large." }, { status: 413 }); }
      chunks.push(value);
    }
    const body: unknown = JSON.parse(Buffer.concat(chunks).toString("utf8"));
    if (!body || typeof body !== "object" || !("password" in body) || typeof body.password !== "string" || body.password.length < 1 || body.password.length > 1024) return NextResponse.json({ detail: "Enter your owner password." }, { status: 400 });
    const base = new URL(process.env.BACKEND_URL ?? "http://127.0.0.1:8000");
    if (!["http:", "https:"].includes(base.protocol) || base.username || base.password) throw new Error("Invalid backend");
    base.pathname = "/api/auth/login"; base.search = "";
    const result = await fetch(base, { method: "POST", headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body: JSON.stringify({ password: body.password }), cache: "no-store", redirect: "error", signal: AbortSignal.timeout(15_000) });
    if (!result.ok) return NextResponse.json({ detail: result.status === 401 ? "The password is incorrect." : result.status === 429 ? "Too many sign-in attempts. Try again later." : "Authentication is unavailable. Check the backend configuration." }, { status: result.status === 401 || result.status === 429 ? result.status : 503 });
    const authenticated: unknown = await result.json();
    if (!authenticated || typeof authenticated !== "object" || !("authenticated" in authenticated) || authenticated.authenticated !== true) throw new Error("Invalid authentication response");
    const response = NextResponse.json({ authenticated: true }, { headers: { "Cache-Control": "no-store" } });
    response.cookies.set(SESSION_COOKIE, createSession(), sessionCookieOptions());
    return response;
  } catch { return NextResponse.json({ detail: "Unable to sign in. Check that the backend is running." }, { status: 503 }); }
}
