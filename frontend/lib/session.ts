import { createHmac, randomBytes, timingSafeEqual } from "node:crypto";
import type { NextRequest } from "next/server";

export const SESSION_COOKIE = "wolf_session";
export const SESSION_SECONDS = 8 * 60 * 60;

function secret(): string {
  const value = process.env.SESSION_SECRET;
  if (!value || value.length < 32) throw new Error("SESSION_SECRET must contain at least 32 characters.");
  return value;
}

export function createSession(now = Math.floor(Date.now() / 1000)): string {
  const payload = Buffer.from(JSON.stringify({ sub: "owner", iat: now, exp: now + SESSION_SECONDS, nonce: randomBytes(16).toString("hex") })).toString("base64url");
  return `${payload}.${createHmac("sha256", secret()).update(payload).digest("base64url")}`;
}

export function verifySession(value: string | undefined, now = Math.floor(Date.now() / 1000)): boolean {
  if (!value || value.length > 1024) return false;
  try {
    const parts = value.split(".");
    if (parts.length !== 2 || !parts.every((part) => /^[A-Za-z0-9_-]+$/.test(part))) return false;
    const expected = createHmac("sha256", secret()).update(parts[0]).digest();
    const supplied = Buffer.from(parts[1], "base64url");
    if (expected.length !== supplied.length || !timingSafeEqual(expected, supplied)) return false;
    const payload: unknown = JSON.parse(Buffer.from(parts[0], "base64url").toString("utf8"));
    if (!payload || typeof payload !== "object" || !("sub" in payload) || !("exp" in payload) || !("iat" in payload)) return false;
    return payload.sub === "owner" && typeof payload.exp === "number" && typeof payload.iat === "number" && Number.isInteger(payload.exp) && Number.isInteger(payload.iat) && payload.iat <= now + 30 && payload.exp > now && payload.exp - payload.iat === SESSION_SECONDS;
  } catch { return false; }
}

export function applicationOrigin(): string {
  return new URL(process.env.APP_URL ?? "http://localhost:3000").origin;
}

export function sameOriginMutation(request: NextRequest): boolean {
  try {
    return request.headers.get("sec-fetch-site") !== "cross-site" && request.headers.get("origin") === applicationOrigin();
  } catch { return false; }
}

export function sessionCookieOptions() {
  return { httpOnly: true, secure: applicationOrigin().startsWith("https://"), sameSite: "strict" as const, path: "/", maxAge: SESSION_SECONDS };
}
