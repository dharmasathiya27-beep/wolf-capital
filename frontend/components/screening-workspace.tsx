"use client";
import { useState } from "react";
import { Play, RefreshCw } from "lucide-react";
import { useApi } from "@/hooks/use-api";
import { api } from "@/lib/api";
import { dateLabel } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, Loading, Panel, SectionTitle, Tag } from "@/components/ui";
import { Evidence, Timestamp } from "@/components/evidence";
import { JobStatus } from "@/components/job-status";
import type { Job, ScreeningResponse } from "@/types/api";

export function ScreeningWorkspace({ strategy }: { strategy: string }) {
  const { data, error, loading, reload } = useApi<ScreeningResponse>(`screening?strategy=${strategy}`);
  const [job, setJob] = useState<Job | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  async function run() {
    setPending(true); setActionError(null);
    try { setJob(await api<Job>("jobs", { method: "POST", body: JSON.stringify({ kind: "screening", payload: { strategy }, idempotency_key: crypto.randomUUID() }) })); }
    catch (error) { setActionError(error instanceof Error ? error.message : "Could not queue screening."); }
    finally { setPending(false); }
  }
  return <><Panel><SectionTitle title={data?.strategy.name ?? "Research screen"} subtitle="DETERMINISTIC EVIDENCE SCREEN"><div className="inline-actions"><Button variant="ghost" onClick={reload} aria-label="Refresh screening results"><RefreshCw size={16}/></Button><Button onClick={run} disabled={pending}><Play size={15}/>{pending ? "Queuing…" : "Run screen"}</Button></div></SectionTitle><p className="section-description">{data?.strategy.description ?? "Results are calculated by the backend from stored, validated observations."}</p>{actionError && <ErrorState message={actionError}/>} {job && <JobStatus key={job.id} job={job} onComplete={reload}/>} {loading && <Loading/>}{error && <ErrorState message={error} retry={reload}/>} {data && <><div className="coverage-strip"><span>{data.coverage.total_assets} supported securities</span><span>{data.coverage.priced_assets} with prices</span><Timestamp value={data.latest_run}/></div>{data.results.length === 0 ? <EmptyState title="No screening evidence yet" detail="Run this strategy to assess supported securities. Unavailable fundamentals will remain explicit rather than generating invented candidates."/> : <div className="screen-results">{data.results.map((result) => <article className="screen-result" key={result.asset_id}><div className="section-title"><div><h3>{result.asset?.name ?? result.asset_id}</h3><p>{result.asset?.ticker ?? result.asset_id} · {dateLabel(result.as_of, true)}</p></div><Tag color={result.status === "eligible" ? "green" : "amber"}>{result.status.replaceAll("_", " ")}</Tag></div><div className="score-grid"><div><span>Opportunity score</span><strong>{result.opportunity_score === null ? "Unscored" : result.opportunity_score.toFixed(1)}</strong></div><div><span>Financial risk</span><strong>{result.risk_score === null ? "Unscored" : result.risk_score.toFixed(1)}</strong></div><div><span>Data quality</span><strong>{result.data_quality_score.toFixed(1)}</strong></div><div><span>Portfolio suitability</span><strong>{result.portfolio_suitability_score === null ? "Not assessed" : result.portfolio_suitability_score.toFixed(1)}</strong></div></div>{result.missing_fields.length > 0 && <p className="missing-fields">Missing evidence: {result.missing_fields.join(", ")}</p>}{result.risks.length > 0 && <ul className="risk-list">{result.risks.map((risk) => <li key={risk}>{risk}</li>)}</ul>}<details className="assumptions"><summary>Evidence, sources & methodology</summary><Evidence value={result.evidence}/><Evidence value={result.sources}/><Evidence value={result.methodology}/></details></article>)}</div>}<p className="fine-print">Scores are deterministic research indicators, not calibrated success probabilities. A low share price alone is not evidence of value. Coverage is limited to configured sources.</p></>}</Panel></>;
}
