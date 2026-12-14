"use client";
import { useState } from "react";
import { Radar } from "lucide-react";
import { AlertCard } from "@/components/alert-card";
import { JobStatus } from "@/components/job-status";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, Loading, PageHeading, Panel, SectionTitle, Tag } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { api } from "@/lib/api";
import { dateLabel } from "@/lib/format";
import type { Job, RadarResponse } from "@/types/api";

export default function RadarPage() {
  const { data, error, loading, reload } = useApi<RadarResponse>("radar");
  const [job, setJob] = useState<Job | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  async function scan() {
    setActionError(null);
    try { setJob(await api<Job>("jobs", { method: "POST", body: JSON.stringify({ kind: "radar", idempotency_key: crypto.randomUUID() }) })); }
    catch (failure) { setActionError(failure instanceof Error ? failure.message : "Could not queue the scan."); }
  }
  const opportunities = data?.alerts.filter((a) => ["new_opportunity", "score_improvement", "valuation_change"].includes(a.kind)) ?? [];
  return (
    <>
      <PageHeading eyebrow="CONTINUOUS DISCOVERY" title="Opportunity radar" description="Newly admissible candidates and material changes, each tested against your current portfolio before it is flagged." action={<Button onClick={scan}><Radar size={16} />Scan now</Button>} />
      {job && <JobStatus key={job.id} job={job} onComplete={reload} />}
      {actionError && <ErrorState message={actionError} />}
      {loading && <Loading />}
      {error && <ErrorState message={error} retry={reload} />}
      {data && (
        <>
          <p className="tiny-label">Last completed scan: {data.last_run ? dateLabel(data.last_run.created_at, true) : "never"}</p>
          <Panel>
            <SectionTitle title="Opportunity alerts" subtitle="DEDUPLICATED WEEKLY · THRESHOLDS IN SETTINGS" />
            {opportunities.length === 0 ? <EmptyState title="Nothing new" detail="No newly admissible candidate or material change since the last scan." /> : <div className="results-stack">{opportunities.map((a) => <AlertCard key={a.id} alert={a} onChange={reload} />)}</div>}
          </Panel>
          <Panel>
            <SectionTitle title="Research candidates" subtitle="NEWLY ELIGIBLE UNDER A STRATEGY" />
            {data.candidates.length === 0 ? <EmptyState title="No candidates yet" detail="Candidates appear when a security newly passes a strategy screen." /> : (
              <table className="history-table">
                <thead><tr><th>Security</th><th>Strategy</th><th>Opportunity</th><th>Risk</th><th>Admissible</th><th>Next plan</th><th>Detected</th></tr></thead>
                <tbody>{data.candidates.map((c) => <tr key={c.asset_id}><td>{c.ticker}</td><td>{c.strategy.replaceAll("_", " ")}</td><td>{c.opportunity_score ?? "—"}</td><td>{c.risk_score ?? "—"}</td><td>{c.admissible ? "Yes" : c.rejection_reason ?? "No"}</td><td>{c.would_be_funded_next_plan ? <Tag color="green">funded</Tag> : "not funded"}</td><td>{dateLabel(c.detected_at)}</td></tr>)}</tbody>
              </table>
            )}
          </Panel>
        </>
      )}
    </>
  );
}
