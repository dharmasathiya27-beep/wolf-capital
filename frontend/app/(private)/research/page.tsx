"use client";
import { useState, type FormEvent } from "react";
import { BrainCircuit } from "lucide-react";
import { useApi } from "@/hooks/use-api";
import { api } from "@/lib/api";
import { dateLabel } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { AssetPicker } from "@/components/asset-picker";
import { Evidence } from "@/components/evidence";
import { JobStatus } from "@/components/job-status";
import { EmptyState, ErrorState, Loading, PageHeading, Panel, SectionTitle, Tag } from "@/components/ui";
import type { Job, ResearchResponse } from "@/types/api";

export default function ResearchPage() {
  const { data, error, loading, reload } = useApi<ResearchResponse>("research");
  const [job, setJob] = useState<Job | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const fields = new FormData(event.currentTarget); setPending(true); setActionError(null);
    try { setJob(await api<Job>("research", { method: "POST", body: JSON.stringify({ asset_id: fields.get("asset_id"), ...(fields.get("provider") ? { provider: fields.get("provider") } : {}) }) })); }
    catch (error) { setActionError(error instanceof Error ? error.message : "Research could not be queued."); }
    finally { setPending(false); }
  }
  const configured = data?.providers.some((provider) => provider.configured);
  return <><PageHeading eyebrow="EVIDENCE BEFORE INTERPRETATION" title="AI research" description="Five research roles examine the same validated evidence from different perspectives."/>{loading && <Loading/>}{error && <ErrorState message={error} retry={reload}/>}<Panel><SectionTitle title="Commission a research report" subtitle="ON-DEMAND · PROVIDER-INDEPENDENT"><BrainCircuit size={23}/></SectionTitle><p className="section-description">A report may use up to five bounded AI calls: Market Scout, Fundamental Analyst, Multibagger Hunter, Risk Analyst and Portfolio Strategist. Only the selected security’s research evidence is submitted; your complete portfolio is not sent.</p><div className="provider-badges">{data?.providers.map((provider) => <Tag key={provider.id} color={provider.configured ? "green" : "neutral"}>{provider.id} · {provider.configured ? provider.model : "not configured"}</Tag>)}</div>{data && !configured && <div className="notice info"><p>No AI provider is configured. Market research, watchlists and portfolio tools remain available. Configure a provider on the server to enable generation.</p></div>}<form onSubmit={submit}><div className="form-grid"><AssetPicker required/><label>Research provider<select name="provider"><option value="">Default configured provider</option>{data?.providers.filter((provider) => provider.configured).map((provider) => <option key={provider.id} value={provider.id}>{provider.id} · {provider.model}</option>)}</select><small>AI interpretations can be wrong. Reports include evidence, uncertainty and risk.</small></label></div>{actionError && <ErrorState message={actionError}/>}<div className="form-actions"><Button type="submit" disabled={pending || !configured}>{pending ? "Queuing research…" : "Generate research report"}</Button></div></form>{job && <JobStatus key={job.id} job={job} onComplete={reload}/>}</Panel><div className="results-stack">{data?.items.map((report) => <Panel key={report.id}><SectionTitle title={`Research · ${report.asset_id}`} subtitle={`${report.provider ?? "AI"} · ${dateLabel(report.created_at, true)}`}><Tag color="amber">AI-GENERATED</Tag></SectionTitle><Evidence value={report.report ?? report.roles ?? report}/></Panel>)}</div>{data?.items.length === 0 && <Panel><EmptyState title="Your research library starts here" detail="Completed reports will remain available with their evidence and timestamps. No report is generated without a configured provider."/></Panel>}</>;
}
