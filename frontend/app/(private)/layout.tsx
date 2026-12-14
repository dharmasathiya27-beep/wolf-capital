import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { Shell } from "@/components/shell";
import { SESSION_COOKIE, verifySession } from "@/lib/session";

export const dynamic = "force-dynamic";

export default async function PrivateLayout({ children }: { children: React.ReactNode }) {
  if (!verifySession((await cookies()).get(SESSION_COOKIE)?.value)) redirect("/login");
  let docsUrl = "http://localhost:8000/docs";
  try { const url = new URL(process.env.BACKEND_PUBLIC_URL ?? "http://localhost:8000"); if (["http:", "https:"].includes(url.protocol)) { url.pathname = "/docs"; url.search = ""; docsUrl = url.toString(); } } catch { /* Keep the documented local fallback. */ }
  return <Shell docsUrl={docsUrl}>{children}</Shell>;
}
