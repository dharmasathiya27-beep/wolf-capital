"use client";
import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { BudgetControl } from "@/components/budget-control";
import { JobStatus } from "@/components/job-status";
import { PlanItemCard, PlanOverview } from "@/components/plan-view";
import { EmptyState, ErrorState, Loading, PageHeading, Panel, SectionTitle, Tag } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { api } from "@/lib/api";
import { dateLabel, money } from "@/lib/format";
import type { Job, Plan, PlanSummary, Settings } from "@/types/api";

const ORDER = ["BUY", "ACCUMULATE", "REDUCE", "EXIT", "HOLD", "WATCH", "WAIT"];
const GROUPS: Record<string, string> = {
  BUY: "Invest this month",
  ACCUMULATE: "Invest this month",
  REDUCE: "Proposed sales (separate from your contribution)",
  EXIT: "Proposed sales (separate from your contribution)",
  HOLD: "Existing holdings",
  WATCH: "Watching — admissible but not funded",
  WAIT: "Cash",
};

export default function PlannerPage() {
  const latest = useApi<{ plan: Plan | null }>("plans/latest");
  const history = useApi<{ items: PlanSummary[] }>("plans");
  const settings = useApi<Settings>("settings");
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const refresh = () => { latest.reload(); history.reload(); };
  async function assess() {
    setPending(true); setError(null);
    try { setJob(await api<Job>("plans", { method: "POST", body: JSON.stringify({ idempotency_key: crypto.randomUUID() }) })); }
    catch (failure) { setError(failure instanceof Error ? failure.message : "Could not queue the assessment."); }
    finally { setPending(false); }
  }
  const plan = latest.data?.plan;
  const groups = plan ? ORDER.filter((action, index) => ORDER.findIndex((other) => GROUPS[other] === GROUPS[action]) === index).map((action) => ({ title: GROUPS[action], items: plan.items.filter((item) => GROUPS[item.action] === GROUPS[action]) })).filter((group) => group.items.length) : [];
  return (
    <>
      <PageHeading eyebrow="WHAT TO INVEST IN NEXT" title="Monthly investment plan" description="A constrained, evidence-backed proposal for your next contribution. You approve, modify or reject each suggestion; nothing is executed." />
      <Panel>
        <SectionTitle title="Contribution and reassessment" subtitle="EVENT-DRIVEN · RUNS AS A BACKGROUND JOB">
          <Button onClick={assess} disabled={pending}><RefreshCw size={15} />{pending ? "Queuing…" : "Run fresh assessment"}</Button>
        </SectionTitle>
        {settings.data && <BudgetControl settings={settings.data} onRecalculated={() => { settings.reload(); refresh(); }} />}
        {job && <JobStatus key={job.id} job={job} onComplete={refresh} />}
        {error && <ErrorState message={error} />}
      </Panel>
      {latest.loading && <Loading />}
      {latest.error && <ErrorState message={latest.error} retry={latest.reload} />}
      {latest.data && !plan && <Panel><EmptyState title="No plan yet" detail="Run a fresh assessment. With insufficient or stale evidence the plan will retain cash rather than invent recommendations." /></Panel>}
      {plan && (
        <>
          <PlanOverview plan={plan} />
          {groups.map((group) => (
            <Panel key={group.title}>
              <SectionTitle title={group.title} subtitle={`${group.items.length} ITEM${group.items.length === 1 ? "" : "S"}`} />
              <div className="results-stack">{group.items.map((item) => <PlanItemCard key={item.id} item={item} onDecided={latest.reload} />)}</div>
            </Panel>
          ))}
        </>
      )}
      {history.data && history.data.items.length > 1 && (
        <Panel>
          <SectionTitle title="Plan history" subtitle="IMMUTABLE · NEVER OVERWRITTEN" />
          <table className="history-table">
            <thead><tr><th>Version</th><th>Created</th><th>Trigger</th><th>Budget</th><th>Purchases</th><th>Cash</th><th>Buys</th></tr></thead>
            <tbody>{history.data.items.map((row) => <tr key={row.id}><td>v{row.version}</td><td>{dateLabel(row.created_at, true)}</td><td>{row.trigger.replaceAll("_", " ")}</td><td>{money(row.budget_gbp)}</td><td>{money(row.purchases_gbp)}</td><td>{money(row.cash_retained_gbp)}</td><td>{row.recommendations}{row.partial && <> <Tag color="amber">partial</Tag></>}</td></tr>)}</tbody>
          </table>
        </Panel>
      )}
    </>
  );
}
