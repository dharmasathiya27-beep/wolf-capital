"use client";
import { useState } from "react";
import { Play } from "lucide-react";
import { JobStatus } from "@/components/job-status";
import { Button } from "@/components/ui/button";
import { ErrorState, Loading, PageHeading, Panel, SectionTitle, Tag } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { api } from "@/lib/api";
import { dateLabel } from "@/lib/format";
import type { Job, Pipeline } from "@/types/api";

const RUNNABLE = ["fx", "prices", "indicators", "fundamentals", "screening", "radar", "news", "universe", "portfolio"];

export default function PipelinePage() {
  const { data, error, loading, reload } = useApi<Pipeline>("pipeline");
  const [job, setJob] = useState<Job | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  async function run(kind: string) {
    setActionError(null);
    try { setJob(await api<Job>("jobs", { method: "POST", body: JSON.stringify({ kind, idempotency_key: crypto.randomUUID() }) })); }
    catch (failure) { setActionError(failure instanceof Error ? failure.message : "Could not queue the job."); }
  }
  return (
    <>
      <PageHeading eyebrow="OPERATIONS" title="Data pipeline monitoring" description="Workflow history, data freshness and provider status. Staged collection: prices → screening → radar → monthly plan." />
      {job && <JobStatus key={job.id} job={job} onComplete={reload} />}
      {actionError && <ErrorState message={actionError} />}
      {loading && <Loading />}
      {error && <ErrorState message={error} retry={reload} />}
      {data && (
        <>
          <Panel>
            <SectionTitle title="Freshness" subtitle={`JOB BACKEND ${data.job_backend.toUpperCase()} · ${data.market_data_mode.toUpperCase()} DATA`} />
            <div className="kv-grid">
              <div><span>Latest live screen</span><strong>{dateLabel(data.latest_live_screen, true)}</strong></div>
              <div><span>Latest ECB FX date</span><strong>{dateLabel(data.latest_fx_date)}</strong></div>
              {Object.entries(data.counts).map(([key, value]) => <div key={key}><span>{key.replaceAll("_", " ")}</span><strong>{value.toLocaleString("en-GB")}</strong></div>)}
            </div>
          </Panel>
          <Panel>
            <SectionTitle title="Workflows" subtitle="IDEMPOTENT · RETRIED · HISTORY RETAINED" />
            <table className="history-table">
              <thead><tr><th>Workflow</th><th>Latest status</th><th>Latest run</th><th>Last success</th><th /></tr></thead>
              <tbody>{Object.entries(data.workflows).map(([kind, row]) => <tr key={kind}><td>{kind}</td><td>{row.latest ? <Tag color={row.latest.status === "failed" ? "red" : row.latest.status === "completed" ? "green" : "neutral"}>{row.latest.status}</Tag> : "never run"}{row.latest?.error ? ` (${row.latest.error})` : ""}</td><td>{dateLabel(row.latest?.created_at ?? null, true)}</td><td>{dateLabel(row.last_success_at, true)}</td><td>{RUNNABLE.includes(kind) && <Button variant="ghost" onClick={() => run(kind)} aria-label={`Run ${kind}`}><Play size={14} /></Button>}</td></tr>)}</tbody>
            </table>
          </Panel>
          <Panel>
            <SectionTitle title="Providers" subtitle="LAST VALIDATED RETRIEVAL" />
            <table className="history-table"><tbody>{data.providers.map((p) => <tr key={`${p.source}-${p.mode}`}><td>{p.source}</td><td>{p.mode}</td><td>{p.validation_status}</td><td>{dateLabel(p.last_successful_update, true)}</td></tr>)}</tbody></table>
          </Panel>
        </>
      )}
    </>
  );
}
