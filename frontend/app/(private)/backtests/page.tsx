"use client";
import { useState } from "react";
import { JobStatus } from "@/components/job-status";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, Loading, PageHeading, Panel, SectionTitle, Tag } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { api } from "@/lib/api";
import { dateLabel } from "@/lib/format";
import type { Job } from "@/types/api";

interface Evaluation {
  id: string; strategy: string; created_at: string; periods: number; testable: boolean; rules_hash: string;
  metrics: Record<string, number | null>; benchmark_metrics: Record<string, number | null> | null;
  excess_total_return: number | null; average_turnover: number | null; cash_periods?: number; limitations: string[];
}
const STRATEGIES = ["wealth_builder", "crypto", "growth", "turnaround", "emerging_growth", "small_cap", "moonshot"];
const pct = (v: number | null | undefined) => (typeof v === "number" ? `${(v * 100).toFixed(1)}%` : "—");
const num = (v: number | null | undefined) => (typeof v === "number" ? v.toFixed(2) : "—");

export default function BacktestsPage() {
  const { data, error, loading, reload } = useApi<{ items: Evaluation[] }>("backtests");
  const [job, setJob] = useState<Job | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  async function run(strategy: string) {
    setActionError(null);
    try { setJob(await api<Job>("jobs", { method: "POST", body: JSON.stringify({ kind: "backtest", payload: { strategy }, idempotency_key: crypto.randomUUID() }) })); }
    catch (failure) { setActionError(failure instanceof Error ? failure.message : "Could not queue the evaluation."); }
  }
  return (
    <>
      <PageHeading eyebrow="MEASURE BEFORE TRUSTING" title="Strategy backtesting" description="Walk-forward evaluation on stored history. Each decision sees only data available on its date. Rule changes are versioned by hash and never activated automatically." />
      <Panel>
        <SectionTitle title="Run an evaluation" subtitle="MONTHLY REBALANCE · 30 BPS ROUND-TRIP COSTS" />
        <div className="inline-actions">{STRATEGIES.map((s) => <Button key={s} variant="ghost" onClick={() => run(s)}>{s.replaceAll("_", " ")}</Button>)}</div>
        {job && <JobStatus key={job.id} job={job} onComplete={reload} />}
        {actionError && <ErrorState message={actionError} />}
      </Panel>
      {loading && <Loading />}
      {error && <ErrorState message={error} retry={reload} />}
      {data && (data.items.length === 0 ? <Panel><EmptyState title="No evaluations yet" detail="Run a strategy above. Strategies that need point-in-time fundamentals are reported as untestable." /></Panel> : (
        <Panel>
          <SectionTitle title="Evaluations" subtitle="RETAINED HISTORY" />
          <table className="history-table">
            <thead><tr><th>Strategy</th><th>Run</th><th>Periods</th><th>Total</th><th>CAGR</th><th>Vol</th><th>Sharpe</th><th>Sortino</th><th>Max DD</th><th>vs benchmark</th><th>Turnover</th></tr></thead>
            <tbody>{data.items.map((e) => <tr key={e.id}><td>{e.strategy.replaceAll("_", " ")} {!e.testable && <Tag color="amber">untestable</Tag>}<br /><span className="tiny-label">rules {e.rules_hash}</span></td><td>{dateLabel(e.created_at, true)}</td><td>{e.periods}{e.cash_periods ? ` (${e.cash_periods} in cash)` : ""}</td><td>{pct(e.metrics.total_return)}</td><td>{pct(e.metrics.cagr)}</td><td>{pct(e.metrics.volatility)}</td><td>{num(e.metrics.sharpe)}</td><td>{num(e.metrics.sortino)}</td><td>{pct(e.metrics.max_drawdown)}</td><td>{pct(e.excess_total_return)}</td><td>{pct(e.average_turnover)}</td></tr>)}</tbody>
          </table>
          <ul className="evidence-list">{data.items[0].limitations.map((n) => <li key={n}>{n}</li>)}</ul>
        </Panel>
      ))}
    </>
  );
}
