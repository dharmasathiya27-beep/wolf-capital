"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { ErrorState } from "@/components/ui";
import { JobStatus } from "@/components/job-status";
import { api } from "@/lib/api";
import { money } from "@/lib/format";
import type { Job, Settings } from "@/types/api";

/** Saving a new budget queues a fresh assessment; the plan is shown only once that job completes. */
export function BudgetControl({ settings, onRecalculated }: { settings: Settings; onRecalculated: () => void }) {
  const [value, setValue] = useState(String(Number(settings.monthly_budget_gbp)));
  const [job, setJob] = useState<Job | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const valid = /^\d{1,7}(\.\d{1,2})?$/.test(value);
  async function save() {
    setPending(true);
    setError(null);
    try {
      const updated = await api<Settings>("settings", { method: "PATCH", body: JSON.stringify({ monthly_budget_gbp: Number(value).toFixed(2) }) });
      setJob(updated.replan_job ?? null);
      if (!updated.replan_job) setError("Budget unchanged; no recalculation was needed.");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not save the budget.");
    } finally {
      setPending(false);
    }
  }
  return (
    <div className="budget-control">
      <label htmlFor="monthly-budget">Monthly investment budget (GBP)</label>
      <div className="inline-actions">
        <span className="currency-input"><span>£</span><input id="monthly-budget" inputMode="decimal" value={value} onChange={(event) => setValue(event.target.value)} aria-invalid={!valid} /></span>
        <Button onClick={save} disabled={pending || !valid}>{pending ? "Saving…" : "Save and recalculate"}</Button>
      </div>
      <p className="tiny-label">Current: {money(settings.monthly_budget_gbp)} / month. A change triggers a fresh assessment of holdings, category gaps, limits and candidates — not a scaled copy of the last plan.</p>
      {job && (
        <>
          <p className="tiny-label">Recalculating your plan. The new plan appears only after the job completes.</p>
          <JobStatus key={job.id} job={job} onComplete={onRecalculated} />
        </>
      )}
      {error && <ErrorState message={error} />}
    </div>
  );
}
