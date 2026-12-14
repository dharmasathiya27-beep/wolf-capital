"use client";

import { useState } from "react";
import { Check, Pencil, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ErrorState, Panel, SectionTitle, Tag } from "@/components/ui";
import { api } from "@/lib/api";
import { dateLabel, money } from "@/lib/format";
import type { Plan, PlanDecision, PlanItem } from "@/types/api";

const ACTION_COLOR: Record<string, "green" | "amber" | "neutral" | "red"> = {
  BUY: "green",
  ACCUMULATE: "green",
  HOLD: "neutral",
  REDUCE: "amber",
  EXIT: "red",
  WATCH: "neutral",
  WAIT: "neutral",
};
const DECIDABLE = new Set(["BUY", "ACCUMULATE", "REDUCE", "EXIT"]);
const CATEGORY: Record<string, string> = {
  wealth_builder: "Wealth builder",
  growth: "Growth",
  multibagger: "Multibagger",
  crypto: "Crypto",
  cash: "Cash",
};

function pct(value: unknown) {
  return typeof value === "number" ? `${value.toFixed(1)}%` : "—";
}

function Decision({ item, onDecided }: { item: PlanItem; onDecided: () => void }) {
  const [amount, setAmount] = useState(item.amount_gbp);
  const [editing, setEditing] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const current = item.decision;
  async function decide(decision: PlanDecision["decision"]) {
    setPending(true);
    setError(null);
    try {
      await api(`plans/${item.plan_id}/items/${item.id}/decision`, {
        method: "POST",
        body: JSON.stringify(decision === "modify" ? { decision, amount_gbp: amount } : { decision }),
      });
      setEditing(false);
      onDecided();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not record the decision.");
    } finally {
      setPending(false);
    }
  }
  return (
    <div className="decision-bar">
      {current ? (
        <span className="decision-state">
          <Tag color={current.decision === "reject" ? "amber" : "green"}>
            {current.decision === "approve" ? "Approved" : current.decision === "reject" ? "Rejected" : `Modified to ${money(current.amount_gbp)}`}
          </Tag>
          <span className="tiny-label">Recorded {dateLabel(current.decided_at, true)} · not executed</span>
        </span>
      ) : (
        <span className="tiny-label">Awaiting your decision</span>
      )}
      <div className="inline-actions">
        {editing ? (
          <>
            <label className="sr-only" htmlFor={`amount-${item.id}`}>Modified amount in GBP</label>
            <input id={`amount-${item.id}`} className="amount-input" inputMode="decimal" value={amount} onChange={(event) => setAmount(event.target.value)} />
            <Button onClick={() => decide("modify")} disabled={pending}>Save</Button>
            <Button variant="ghost" onClick={() => setEditing(false)}>Cancel</Button>
          </>
        ) : (
          <>
            <Button onClick={() => decide("approve")} disabled={pending}><Check size={15} />Approve</Button>
            <Button variant="ghost" onClick={() => setEditing(true)} disabled={pending}><Pencil size={15} />Modify</Button>
            <Button variant="ghost" onClick={() => decide("reject")} disabled={pending}><X size={15} />Reject</Button>
          </>
        )}
      </div>
      {error && <ErrorState message={error} />}
    </div>
  );
}

export function PlanItemCard({ item, onDecided }: { item: PlanItem; onDecided: () => void }) {
  if (item.action === "WAIT") {
    return (
      <article className="plan-item">
        <header>
          <div><Tag>WAIT</Tag><h3>Retain cash</h3></div>
          <strong>{money(item.amount_gbp)}</strong>
        </header>
        <ul className="risk-list">{item.reasons?.map((reason) => <li key={reason}>{reason}</li>)}</ul>
      </article>
    );
  }
  const impact = item.portfolio_impact ?? {};
  return (
    <article className="plan-item">
      <header>
        <div>
          <Tag color={ACTION_COLOR[item.action]}>{item.action}</Tag>
          <h3>{item.name ?? item.ticker}</h3>
          <p className="tiny-label">
            {item.ticker} · {item.exchange ?? "exchange unknown"} · {CATEGORY[item.category] ?? item.category}
            {item.strategy_name ? ` · ${item.strategy_name}` : ""}
          </p>
        </div>
        {Number(item.amount_gbp) > 0 && <strong>{money(item.amount_gbp)}</strong>}
      </header>
      {item.thesis && <p>{item.thesis}</p>}
      {item.selection && <p className="tiny-label">{item.selection} {item.why_not_selected ?? ""}</p>}
      <div className="kv-grid">
        <div><span>Price</span><strong>{item.price ? money(item.price, item.price_currency ?? "GBP") : "—"}</strong><em>{dateLabel(item.price_as_of ?? null, true)}</em></div>
        <div><span>Opportunity</span><strong>{item.scores?.opportunity ?? "—"}</strong><em>risk {item.scores?.risk ?? "—"} · data {item.scores?.data_quality ?? "—"}</em></div>
        <div><span>Weight</span><strong>{pct(impact.weight_before_pct)} → {pct(impact.weight_after_pct)}</strong><em>{String(impact.sector ?? "")}</em></div>
        <div><span>Estimated costs</span><strong>{item.estimated_costs?.total_gbp ? money(item.estimated_costs.total_gbp) : "—"}</strong><em>fee + FX conversion</em></div>
        <div><span>Broker</span><strong>{item.eligibility?.status ?? "—"}</strong><em>{item.eligibility?.reasons?.[0] ?? ""}</em></div>
      </div>
      {item.valuation_assessment && <p className="fine-print">{item.valuation_assessment}</p>}
      {item.risks && item.risks.length > 0 && <ul className="risk-list">{item.risks.map((risk) => <li key={risk}>{risk}</li>)}</ul>}
      <details className="assumptions">
        <summary>Evidence, alternatives and limitations</summary>
        {item.evidence && item.evidence.length > 0 && (
          <table className="history-table"><tbody>{item.evidence.map((row) => <tr key={row.metric}><td>{row.metric.replaceAll("_", " ")}</td><td>{row.value.toLocaleString("en-GB", { maximumFractionDigits: 4 })}</td><td>{row.passed ? "met" : "not met"}{row.required ? " · required" : ""}</td></tr>)}</tbody></table>
        )}
        {item.sources?.map((source, index) => <p className="tiny-label" key={index}>Source: {source.source} · {dateLabel(source.as_of ?? null, true)}</p>)}
        {item.alternatives && item.alternatives.length > 0 && <><h4>Alternatives considered</h4><ul className="evidence-list">{item.alternatives.map((alt) => <li key={alt.ticker}>{alt.ticker} (score {alt.composite_score}) — {alt.why_not_preferred}</li>)}</ul></>}
        {item.stability && <p className="tiny-label">{item.stability}</p>}
        <ul className="evidence-list">{item.confidence_limitations?.map((note) => <li key={note}>{note}</li>)}</ul>
      </details>
      {DECIDABLE.has(item.action) && <Decision item={item} onDecided={onDecided} />}
    </article>
  );
}

export function PlanOverview({ plan }: { plan: Plan }) {
  return (
    <Panel>
      <SectionTitle title={`Plan v${plan.version} · ${money(plan.budget_gbp)} contribution`} subtitle={`${plan.kind === "initial" ? "INITIAL PORTFOLIO" : "REBALANCE"} · ${plan.trigger.replaceAll("_", " ").toUpperCase()} · ${dateLabel(plan.created_at, true)}`}>
        <Tag color={plan.validation.passed ? "green" : "red"}>{plan.validation.passed ? "Limits validated" : "Validation failed"}</Tag>
      </SectionTitle>
      <div className="kv-grid">
        <div><span>Available</span><strong>{money(plan.funding.available_gbp)}</strong><em>new {money(plan.funding.new_contribution_gbp)} + cash {money(plan.funding.existing_cash_gbp)}</em></div>
        <div><span>Purchases</span><strong>{money(plan.purchases_gbp)}</strong><em>costs {money(plan.estimated_costs_gbp)}</em></div>
        <div><span>Cash retained</span><strong>{money(plan.cash_retained_gbp)}</strong><em>reserve {money(plan.reserve_gbp)}</em></div>
        <div><span>Universe</span><strong>{plan.universe.admitted_candidates} admitted</strong><em>{plan.universe.screened_assets} screened · {plan.universe.rejected_after_screen} rejected after screen</em></div>
      </div>
      <table className="history-table">
        <thead><tr><th>Category</th><th>Target</th><th>Budget</th><th>Planned</th><th>After</th></tr></thead>
        <tbody>{plan.categories.map((row) => <tr key={row.category}><td>{CATEGORY[row.category]}</td><td>{row.target_pct}%</td><td>{money(row.budget_gbp)}</td><td>{money(row.planned_gbp)}</td><td>{pct(row.after_pct)}</td></tr>)}</tbody>
      </table>
      <h4>What changed</h4>
      <ul className="evidence-list">{plan.changes_from_previous.map((note) => <li key={note}>{note}</li>)}</ul>
      {plan.goal_impact.length > 0 && (
        <>
          <h4>Goal impact at this contribution</h4>
          <ul className="evidence-list">{plan.goal_impact.map((goal) => <li key={goal.goal_id}>{goal.name}: projected {money(goal.projected_value_gbp)} at {(goal.assumed_annual_return * 100).toFixed(1)}% assumed — {goal.on_track ? "on track" : `shortfall ${money(goal.shortfall_gbp)}; requires ${money(goal.required_monthly_gbp)}/month`}</li>)}</ul>
        </>
      )}
      {!plan.validation.passed && <ul className="risk-list">{plan.validation.violations.map((v) => <li key={v}>{v}</li>)}</ul>}
      <details className="assumptions">
        <summary>Rejected after screening ({plan.rejections.length}) and limitations</summary>
        <ul className="evidence-list">{plan.rejections.map((row, index) => <li key={index}>{row.ticker} ({row.strategy}): {row.reason}</li>)}</ul>
        <ul className="evidence-list">{plan.limitations.map((note) => <li key={note}>{note}</li>)}</ul>
        <p className="tiny-label">{plan.method}</p>
      </details>
    </Panel>
  );
}
