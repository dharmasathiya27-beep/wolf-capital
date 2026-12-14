"use client";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { ErrorState, Tag } from "@/components/ui";
import { api } from "@/lib/api";
import { dateLabel } from "@/lib/format";
import type { Alert } from "@/types/api";

const COLOR = { info: "neutral", low: "neutral", medium: "amber", high: "red" } as const;

export function AlertCard({ alert, onChange }: { alert: Alert; onChange: () => void }) {
  const [error, setError] = useState<string | null>(null);
  async function update(status: "acknowledged" | "dismissed") {
    try { await api(`alerts/${alert.id}`, { method: "PATCH", body: JSON.stringify({ status }) }); onChange(); }
    catch (failure) { setError(failure instanceof Error ? failure.message : "Could not update the alert."); }
  }
  return (
    <article className="plan-item">
      <header>
        <div>
          <Tag color={COLOR[alert.severity]}>{alert.urgent ? "URGENT · " : ""}{alert.severity.toUpperCase()}</Tag>
          <h3>{alert.name ?? alert.ticker} · {alert.kind.replaceAll("_", " ")}</h3>
          <p className="tiny-label">{alert.ticker} · {dateLabel(alert.created_at, true)}</p>
        </div>
        {alert.consider_for_next_contribution && <Tag color="green">In next plan</Tag>}
      </header>
      <p><strong>What changed.</strong> {alert.what_changed}</p>
      <p><strong>Why it matters.</strong> {alert.why_it_matters}</p>
      <p className="fine-print">{alert.upside_downside}</p>
      <p><strong>Next step.</strong> {alert.next_step}</p>
      {alert.evidence.length > 0 && <p className="tiny-label">Evidence: {alert.evidence.map((e) => `${e.source} (${dateLabel(e.as_of ?? null)})`).join("; ")}</p>}
      <div className="inline-actions">
        <Button variant="ghost" onClick={() => update("acknowledged")}>Acknowledge</Button>
        <Button variant="ghost" onClick={() => update("dismissed")}>Dismiss</Button>
      </div>
      {error && <ErrorState message={error} />}
    </article>
  );
}
