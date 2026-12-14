"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ErrorState, Tag } from "@/components/ui";
import type { Job } from "@/types/api";

export function JobStatus({ job: initial, onComplete }: { job: Job; onComplete?: () => void }) {
  const [job, setJob] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (["completed", "succeeded", "failed", "cancelled"].includes(job.status)) return;
    const controller = new AbortController();
    const timer = setTimeout(() => { api<Job>(`jobs/${encodeURIComponent(job.id)}`, { signal: controller.signal }).then((next) => { setJob(next); setError(null); if (["completed", "succeeded"].includes(next.status)) onComplete?.(); }).catch((error: unknown) => { if (!controller.signal.aborted) setError(error instanceof Error ? error.message : "Could not check the job."); }); }, 2500);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [job, onComplete, error]);
  return <div className="job-status" role="status"><Tag color={job.status === "failed" ? "amber" : "green"}>{job.status}</Tag><span>{job.kind} · {job.id}</span>{job.error && <p className="inline-error">{job.error}</p>}{error && <ErrorState message={error}/>}</div>;
}
