"use client";
import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { Panel, SectionTitle, Tag } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { dateLabel, money } from "@/lib/format";
import type { GoalIntelligence, Pipeline, Plan, PortfolioSummary, RadarResponse } from "@/types/api";

/** Answers the six Command Centre questions from stored, validated results only. */
export function CommandCentre() {
  const summary = useApi<PortfolioSummary>("portfolios/personal/summary");
  const latest = useApi<{ plan: Plan | null }>("plans/latest");
  const radar = useApi<RadarResponse>("radar");
  const goals = useApi<GoalIntelligence[]>("goals/intelligence");
  const pipeline = useApi<Pipeline>("pipeline");
  const plan = latest.data?.plan;
  const buys = plan?.items.filter((i) => i.action === "BUY" || i.action === "ACCUMULATE") ?? [];
  const opportunities = radar.data?.alerts.filter((a) => a.kind === "new_opportunity").slice(0, 3) ?? [];
  const warnings = radar.data?.alerts.filter((a) => ["thesis_deterioration", "risk_increase", "stale_data"].includes(a.kind)) ?? [];
  const value = summary.data?.total_value_gbp;
  return (
    <div className="command-grid">
      <Panel>
        <SectionTitle title="Portfolio" subtitle="RECORDED TRANSACTIONS ONLY" />
        <div className="stat-value">{value ? money(value) : summary.data ? "Not fully valued" : "—"}</div>
        <p className="tiny-label">
          Invested {money(summary.data?.total_invested_gbp ?? null)} · unrealised {summary.data?.unrealised_pnl_gbp ? money(summary.data.unrealised_pnl_gbp) : "unavailable"}
        </p>
        <Link className="text-button" href="/portfolio">Portfolio <ArrowUpRight size={14} /></Link>
      </Panel>
      <Panel>
        <SectionTitle title="Invest next" subtitle={plan ? `PLAN v${plan.version} · ${dateLabel(plan.created_at)}` : "NO PLAN YET"}>
          {plan && <Tag color={plan.validation.passed ? "green" : "red"}>{money(plan.budget_gbp)}/month</Tag>}
        </SectionTitle>
        {plan ? (
          <ul className="evidence-list">
            {buys.slice(0, 6).map((i) => <li key={i.id}><strong>{i.action}</strong> {i.ticker} — {money(i.amount_gbp)}</li>)}
            <li>Retain {money(plan.cash_retained_gbp)} in cash</li>
          </ul>
        ) : <p className="tiny-label">Run a fresh assessment from the monthly plan.</p>}
        <Link className="text-button" href="/planner">Review and approve <ArrowUpRight size={14} /></Link>
      </Panel>
      <Panel>
        <SectionTitle title="New opportunities" subtitle="OPPORTUNITY RADAR" />
        {opportunities.length ? <ul className="evidence-list">{opportunities.map((a) => <li key={a.id}>{a.ticker}: {a.what_changed}</li>)}</ul> : <p className="tiny-label">Nothing newly admissible since the last scan.</p>}
        <Link className="text-button" href="/radar">Radar <ArrowUpRight size={14} /></Link>
      </Panel>
      <Panel>
        <SectionTitle title="Risk warnings" subtitle="HOLDINGS UNDER REVIEW" />
        {warnings.length ? <ul className="risk-list">{warnings.slice(0, 4).map((a) => <li key={a.id}>{a.ticker}: {a.what_changed}</li>)}</ul> : <p className="tiny-label">No open risk warnings.</p>}
        <Link className="text-button" href="/risk">Risk intelligence <ArrowUpRight size={14} /></Link>
      </Panel>
      <Panel>
        <SectionTitle title="Goals" subtitle="BASE-CASE ASSUMPTION, NOT A FORECAST" />
        <ul className="evidence-list">
          {goals.data?.map((g) => <li key={g.goal_id}>{g.name}: {g.achievable_in_base_case ? "on track" : `shortfall ${money(g.scenarios.base.shortfall_gbp)} — needs ${money(g.scenarios.base.required_monthly_gbp)}/month`}</li>)}
        </ul>
        <Link className="text-button" href="/goals">Goal simulator <ArrowUpRight size={14} /></Link>
      </Panel>
      <Panel>
        <SectionTitle title="Data freshness" subtitle="PIPELINE" />
        <p className="tiny-label">Last market scan: {dateLabel(pipeline.data?.latest_live_screen ?? null, true)}</p>
        <p className="tiny-label">Last radar run: {dateLabel(pipeline.data?.workflows.radar?.last_success_at ?? null, true)}</p>
        <p className="tiny-label">ECB FX date: {dateLabel(pipeline.data?.latest_fx_date ?? null)}</p>
        <Link className="text-button" href="/pipeline">Pipeline <ArrowUpRight size={14} /></Link>
      </Panel>
    </div>
  );
}
