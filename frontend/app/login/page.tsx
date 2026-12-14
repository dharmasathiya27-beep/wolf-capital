"use client";

import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { LockKeyhole } from "lucide-react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setError(null); setPending(true);
    const fields = new FormData(event.currentTarget);
    try { await api("auth/login", { method: "POST", body: JSON.stringify({ password: fields.get("password") }) }); router.replace("/"); router.refresh(); }
    catch (error) { setError(error instanceof Error ? error.message : "Unable to sign in."); }
    finally { setPending(false); }
  }
  return <main className="login-page"><div className="login-card"><div className="eyebrow">WOLF CAPITAL · PRIVATE WORKSPACE</div><span className="square-icon"><LockKeyhole size={24}/></span><h1>A clearer perspective.<br/>A private workspace.</h1><p>Sign in to your investment research and planning workspace.</p><form onSubmit={submit}><label htmlFor="owner-password">Owner password</label><input id="owner-password" name="password" type="password" autoComplete="current-password" required maxLength={1024}/>{error && <p className="inline-error" role="alert">{error}</p>}<Button type="submit" disabled={pending}>{pending ? "Signing in…" : "Sign in"}</Button></form><p className="fine-print">Your password is verified by the backend. Sessions expire after eight hours.</p></div></main>;
}
