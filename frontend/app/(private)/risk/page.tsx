"use client";
import { AlertCard } from "@/components/alert-card";
import { EmptyState, ErrorState, Loading, PageHeading, Panel, SectionTitle, Tag } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { money } from "@/lib/format";
import type { Plan, RadarResponse, Settings } from "@/types/api";

const LIMITS: [string, string][] = [
  ["maximum_position_pct", "Maximum single-company position"],
  ["maximum_fund_position_pct", "Maximum diversified-fund position"],
  ["maximum_sector_pct", "Maximum sector exposure"],
  ["maximum_speculative_pct", "Maximum speculative (moonshot) exposure"],
  ["maximum_crypto_pct", "Maximum cryptocurrency exposure"],
  ["minimum_cash_pct", "Minimum cash reserve"],
  ["maximum_turnover_pct", "Maximum monthly turnover"],
  ["maximum_risk_score", "Maximum risk score"],
  ["minimum_data_quality", "Minimum data quality"],
];

export default function RiskPage() {
  const radar = useApi<RadarResponse>("radar");
  const latest = useApi<{ plan: Plan | null }>("plans/latest");
  const settings = useApi<Settings>("settings");
  const warnings = radar.data?.alerts.filter((a) => ["thesis_deterioration", "risk_increase", "stale_data"].includes(a.kind)) ?? [];
  const holdings = latest.data?.plan?.items.filter((i) => ["HOLD", "REDUCE", "EXIT", "ACCUMULATE"].includes(i.action)) ?? [];
  const limits = settings.data?.risk_limits as unknown as Record<string, number | string> | undefined;
  return (
    <>
      <PageHeading eyebrow="PROTECT AGAINST PERMANENT LOSS" title="Risk intelligence" description="Deteriorating theses, stale data and the limits every plan is validated against." />
      {(radar.loading || latest.loading) && <Loading />}
      {radar.error && <ErrorState message={radar.error} retry={radar.reload} />}
      <Panel>
        <SectionTitle title="Portfolio risk warnings" subtitle="FROM THE LATEST RADAR SCAN" />
        {warnings.length === 0 ? <EmptyState title="No open risk warnings" detail="Holdings are re-assessed after every screening run." /> : <div className="results-stack">{warnings.map((a) => <AlertCard key={a.id} alert={a} onChange={radar.reload} />)}</div>}
      </Panel>
      <Panel>
        <SectionTitle title="Holding thesis status" subtitle="AS ASSESSED IN THE LATEST PLAN" />
        {holdings.length === 0 ? <EmptyState title="No recorded holdings" detail="Record actual transactions in the portfolio to monitor holdings." href="/portfolio" action="Open portfolio" /> : (
          <table className="history-table">
            <thead><tr><th>Holding</th><th>Action</th><th>Thesis</th><th>Weight</th><th>Notes</th></tr></thead>
            <tbody>{holdings.map((i) => <tr key={i.id}><td>{i.ticker}</td><td><Tag color={i.action === "EXIT" ? "red" : i.action === "REDUCE" ? "amber" : "neutral"}>{i.action}</Tag></td><td>{i.thesis_status ?? (i.action === "ACCUMULATE" ? "intact" : "—")}</td><td>{typeof i.portfolio_impact?.weight_before_pct === "number" ? `${i.portfolio_impact.weight_before_pct.toFixed(1)}%` : "—"}</td><td>{i.risks?.slice(0, 2).join(" ")}</td></tr>)}</tbody>
          </table>
        )}
      </Panel>
      {limits && (
        <Panel>
          <SectionTitle title="Configured limits" subtitle="CHANGED ONLY BY YOU · EVERY PLAN IS INDEPENDENTLY VALIDATED" />
          <table className="history-table"><tbody>
            {LIMITS.map(([key, label]) => <tr key={key}><td>{label}</td><td>{limits[key] ?? "—"}{key.endsWith("_pct") ? "%" : ""}</td></tr>)}
            <tr><td>Minimum liquidity (average daily turnover)</td><td>{money(String(limits.minimum_liquidity_gbp ?? ""), "GBP", true)}</td></tr>
          </tbody></table>
        </Panel>
      )}
    </>
  );
}
