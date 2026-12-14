"use client";

import Link from "next/link";
import {
  Check,
  ChevronDown,
  Crosshair,
  Plus,
  Settings2,
  X,
} from "lucide-react";
import { useState } from "react";
import type { FormEvent } from "react";
import {
  EmptyState,
  ErrorState,
  Loading,
  PageHeading,
  Panel,
  SectionTitle,
  Tag,
} from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { api } from "@/lib/api";
import { dateLabel, money } from "@/lib/format";
import type { Goal } from "@/types/api";

function GoalForm({
  goal,
  onSaved,
  onClose,
}: {
  goal?: Goal;
  onSaved: () => void;
  onClose: () => void;
}) {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    const fields = new FormData(event.currentTarget);
    try {
      await api(goal ? `goals/${goal.id}` : "goals", {
        method: goal ? "PATCH" : "POST",
        body: JSON.stringify({
          name: fields.get("name"),
          target_gbp: fields.get("target"),
          target_date: fields.get("date"),
          current_value_gbp: fields.get("balance"),
          annual_return: (Number(fields.get("return")) / 100).toFixed(6),
        }),
      });
      onSaved();
      onClose();
    } catch (error) {
      setError(
        error instanceof Error ? error.message : "Could not save the goal.",
      );
    } finally {
      setSaving(false);
    }
  }
  return (
    <Panel className="goal-editor">
      <SectionTitle
        title={goal ? `Edit ${goal.name}` : "Define a new milestone"}
        subtitle="SCENARIO INPUTS"
      >
        <button
          className="icon-button"
          onClick={onClose}
          aria-label="Close goal editor"
        >
          <X size={19} />
        </button>
      </SectionTitle>
      <form onSubmit={submit}>
        <div className="form-grid">
          <label>
            Goal name
            <input
              name="name"
              required
              maxLength={100}
              defaultValue={goal?.name}
              placeholder="A name for your milestone"
            />
          </label>
          <label>
            Target amount (GBP)
            <input
              name="target"
              type="number"
              min="0.01"
              max="1000000000"
              step="0.01"
              required
              defaultValue={goal?.target_gbp}
            />
          </label>
          <label>
            Target date
            <input
              name="date"
              type="date"
              min="2000-01-01"
              max="2100-12-31"
              required
              defaultValue={goal?.target_date}
            />
          </label>
          <label>
            Hypothetical opening balance (GBP)
            <input
              name="balance"
              type="number"
              min="0"
              max="1000000000"
              step="0.01"
              required
              defaultValue={goal?.current_value_gbp ?? "0"}
            />
            <small>
              A planning input, separate from actual portfolio holdings.
            </small>
          </label>
          <label>
            Assumed annual return (%)
            <input
              name="return"
              type="number"
              min="-95"
              max="100"
              step="0.0001"
              required
              defaultValue={
                goal ? Number((goal.annual_return * 100).toFixed(4)) : 5
              }
            />
            <small>Illustrative annual rate. Losses are possible.</small>
          </label>
        </div>
        {error && <ErrorState message={error} />}
        <div className="form-actions">
          <button className="button secondary" type="button" onClick={onClose}>
            Cancel
          </button>
          <button className="button primary" type="submit" disabled={saving}>
            <Check size={16} />
            {saving ? "Saving…" : "Save scenario"}
          </button>
        </div>
      </form>
    </Panel>
  );
}

function GoalResult({ goal, onEdit }: { goal: Goal; onEdit: () => void }) {
  return (
    <Panel className="goal-result">
      <div className="goal-result-header">
        <span className="square-icon">
          <Crosshair size={21} />
        </span>
        <div>
          <h2>{goal.name}</h2>
          <span>Target date · {dateLabel(goal.target_date)}</span>
        </div>
        <button
          className="icon-button"
          onClick={onEdit}
          aria-label={`Edit ${goal.name}`}
        >
          <Settings2 size={18} />
        </button>
      </div>
      <div className="goal-result-target">
        <strong>{money(goal.target_gbp, "GBP", true)}</strong>
        <Tag color="green">{goal.months_remaining} months remaining</Tag>
      </div>
      <div className="goal-progress-label">
        <span>Opening scenario balance · {money(goal.current_value_gbp)}</span>
        <strong>{goal.progress_pct.toFixed(1)}%</strong>
      </div>
      <div
        className="progress-track"
        role="progressbar"
        aria-label={`${goal.name} opening balance as a share of target`}
        aria-valuenow={Math.min(100, Math.max(0, goal.progress_pct))}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <span
          style={{ width: `${Math.min(100, Math.max(0, goal.progress_pct))}%` }}
        />
      </div>
      <div className="goal-result-metrics">
        <div>
          <span>Monthly contribution required</span>
          <strong>
            {goal.required_monthly_gbp === null
              ? "No monthly payment dates"
              : money(goal.required_monthly_gbp)}
          </strong>
        </div>
        <div>
          <span>Projected value at your budget</span>
          <strong>{money(goal.projected_value_gbp)}</strong>
        </div>
        <div>
          <span>Future contributions at your budget</span>
          <strong>{money(goal.contributions_gbp)}</strong>
        </div>
        <div>
          <span>Projected shortfall</span>
          <strong
            className={
              Number(goal.shortfall_gbp) > 0 ? "amber-text" : "green-text"
            }
          >
            {money(goal.shortfall_gbp)}
          </strong>
        </div>
      </div>
      <details className="assumptions">
        <summary>
          Assumptions & calculation notes <ChevronDown size={16} />
        </summary>
        <p>
          Assumed annual return:{" "}
          <strong>{(goal.annual_return * 100).toFixed(1)}%</strong>. Each goal
          independently uses the full monthly budget; these plans do not divide
          contributions between goals.
        </p>
        <ul>
          {goal.assumptions.map((assumption, index) => (
            <li key={index}>{assumption}</li>
          ))}
        </ul>
      </details>
    </Panel>
  );
}

export default function GoalsPage() {
  const { data, error, loading, reload } = useApi<Goal[]>("goals");
  const [editing, setEditing] = useState<Goal | "new" | null>(null);
  return (
    <>
      <PageHeading
        eyebrow="YOUR FUTURE, IN FOCUS"
        title="Financial goals"
        description="Turn a distant ambition into a contribution plan you can understand."
        action={
          <button className="button primary" onClick={() => setEditing("new")}>
            <Plus size={17} />
            Create a goal
          </button>
        }
      />
      <div className="notice info">
        <Crosshair size={19} />
        <div>
          <strong>Explore a scenario, with the assumptions in view.</strong>
          <p>
            Opening balances are hypothetical. Projections apply your{" "}
            <Link href="/settings">monthly budget</Link> independently to each
            goal, with an assumed constant return. They are not forecasts or
            guaranteed outcomes.
          </p>
        </div>
      </div>
      {editing && (
        <GoalForm
          key={editing === "new" ? "new" : editing.id}
          goal={editing === "new" ? undefined : editing}
          onSaved={reload}
          onClose={() => setEditing(null)}
        />
      )}{" "}
      {loading && <Loading />}
      {error && <ErrorState message={error} retry={reload} />}
      <div className="goals-results-grid">
        {data?.map((goal) => (
          <GoalResult
            key={goal.id}
            goal={goal}
            onEdit={() => setEditing(goal)}
          />
        ))}
      </div>
      {data?.length === 0 && (
        <EmptyState
          title="Give your future a milestone"
          detail="Create a goal to explore required monthly contributions and hypothetical outcomes."
        />
      )}
      <p className="standalone-note">
        Scenario values depend on assumptions. Actual investment returns vary,
        and losses, fees, tax and inflation may change the outcome. Advanced
        simulations are planned for a later phase.
      </p>
    </>
  );
}
