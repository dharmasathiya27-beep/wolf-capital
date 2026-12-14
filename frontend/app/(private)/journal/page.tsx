"use client";
import { Evidence } from "@/components/evidence";
import { EmptyState, ErrorState, Loading, PageHeading, Panel, SectionTitle, Tag } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { dateLabel, money } from "@/lib/format";
import type { JournalEntry, JournalResponse } from "@/types/api";

function percent(value: number | null | undefined) {
  return typeof value === "number" ? `${(value * 100).toFixed(1)}%` : "—";
}

function Horizons({ entry }: { entry: JournalEntry }) {
  if (!entry.horizons) return null;
  return (
    <table className="history-table">
      <thead><tr><th>Horizon</th><th>Return</th><th>Benchmark ({entry.benchmark})</th><th>Excess</th><th>Outcome</th></tr></thead>
      <tbody>{Object.entries(entry.horizons).map(([name, row]) => <tr key={name}><td>{name}</td>{row.status === "evaluated" ? <><td>{percent(row.price_return)}</td><td>{percent(row.benchmark_return)}</td><td>{percent(row.excess_return)}</td><td>{row.outcome ?? "—"}</td></> : <td colSpan={4}>{row.status === "pending" ? `Pending until ${dateLabel(row.evaluable_from ?? null)}` : "No stored price data"}</td>}</tr>)}</tbody>
    </table>
  );
}

export default function JournalPage() {
  const { data, error, loading, reload } = useApi<JournalResponse>("journal");
  const summary = data ? Object.entries(data.summary.by_strategy) : [];
  return (
    <>
      <PageHeading eyebrow="REMEMBER THE REASONING" title="Investment decision journal" description="Every recommendation and research record, its evidence, your decision and what happened next. Unsuccessful ideas are kept." />
      {loading && <Loading />}
      {error && <ErrorState message={error} retry={reload} />}
      {summary.length > 0 && (
        <Panel>
          <SectionTitle title="Does the research help?" subtitle="FAVOURABLE OUTCOMES VS BENCHMARK, ALL EVALUATED IDEAS" />
          <table className="history-table"><tbody>{summary.map(([strategy, horizons]) => <tr key={strategy}><td>{strategy.replaceAll("_", " ")}</td>{Object.entries(horizons).map(([h, v]) => <td key={h}>{h}: {v.favourable}/{v.evaluated}</td>)}</tr>)}</tbody></table>
          <ul className="evidence-list">{data?.summary.limitations.map((note) => <li key={note}>{note}</li>)}</ul>
        </Panel>
      )}
      <div className="results-stack">
        {data?.items.map((entry) => (
          <Panel key={entry.id}>
            <SectionTitle title={entry.ticker ?? entry.asset_id} subtitle={dateLabel(entry.created_at, true)}>
              <Tag color={entry.decision === "approved" ? "green" : entry.decision === "rejected" ? "amber" : "neutral"}>{entry.kind === "recommendation" ? `${entry.action} · ${entry.decision}` : "RESEARCH RECORD"}</Tag>
            </SectionTitle>
            <p className="journal-thesis">{entry.thesis}</p>
            <div className="score-grid">
              <div><span>Price at recommendation</span><strong>{money(entry.price_at_analysis, entry.price_currency ?? "GBP")}</strong></div>
              <div><span>Proposed amount</span><strong>{money(entry.proposed_amount_gbp ?? entry.suggested_amount_gbp ?? null)}</strong></div>
              <div><span>Opportunity score</span><strong>{entry.opportunity_score ?? "Unscored"}</strong></div>
              <div><span>Risk score</span><strong>{entry.risk_score ?? "Unscored"}</strong></div>
            </div>
            <Horizons entry={entry} />
            <details className="assumptions"><summary>Original risks, sources & limitations</summary><Evidence value={entry.risks} /><Evidence value={entry.sources} /><Evidence value={entry.limitations} /></details>
            <div className="performance-note"><strong>Latest price comparison</strong>{entry.subsequent_performance ? <Evidence value={entry.subsequent_performance} /> : <p>Not evaluated. No future performance is inferred or backfilled into the original research.</p>}</div>
          </Panel>
        ))}
      </div>
      {data?.items.length === 0 && <Panel><EmptyState title="A record of considered decisions" detail="Monthly plans and completed research create permanent entries. Future outcomes never rewrite the original evidence." /></Panel>}
    </>
  );
}
