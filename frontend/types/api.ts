export interface Asset {
  id: string;
  ticker: string;
  name: string;
  asset_type: "stock" | "etf" | "crypto";
  currency: string;
  exchange: string | null;
  country: string | null;
  mic?: string | null;
  isin?: string | null;
  sector?: string | null;
  industry?: string | null;
  listing_status?: string;
  data_completeness?: number;
  providers?: string[];
  broker_accessible?: boolean | null;
  market_cap_currency?: string | null;
}

export interface Goal {
  id: number;
  name: string;
  target_gbp: string;
  target_date: string;
  current_value_gbp: string;
  annual_return: number;
  progress_pct: number;
  months_remaining: number;
  required_monthly_gbp: string | null;
  projected_value_gbp: string;
  shortfall_gbp: string;
  contributions_gbp: string;
  assumptions: string[];
}

export interface Settings {
  replan_job?: Job | null;
  monthly_budget_gbp: string;
  currency: "GBP";
  allocation: {
    wealth_builder: number;
    growth: number;
    multibagger: number;
    crypto: number;
    cash: number;
  };
  risk_limits?: Record<string, number | string>;
  providers?: unknown;
  schedules?: unknown;
}

export interface Dashboard {
  monthly_budget_gbp: string;
  market_mode: "live" | "fixture";
  ai_enabled: boolean;
  watchlist_count: number;
  goals: Goal[];
  portfolio_tracking_available: boolean;
  portfolio_totals?: Record<string, string | null>;
  job_counts?: Record<string, number>;
}

export interface Snapshot {
  asset: Asset;
  quote: {
    price: string | null;
    currency: string;
    as_of: string | null;
    retrieved_at: string;
    source: string;
    source_url: string | null;
    market_cap: string | null;
    market_cap_currency: string | null;
    pe_ratio: number | null;
    dividend_yield: number | null;
    volume: number | null;
    volume_unit: string;
  };
  history: {
    date: string;
    open: string | null;
    high: string | null;
    low: string | null;
    close: string;
    volume: number | null;
  }[];
  warnings: string[];
  mode: "live" | "fixture";
  stale: boolean;
  history_basis: string;
  indicators?: Record<string, number | string | null>;
}

export interface Coverage {
  total_assets: number; priced_assets: number; exchanges: number; countries: number;
  complete_global_coverage: false; last_successful_update: string | null;
}
export interface UniverseCoverage extends Omit<Coverage, "exchanges" | "countries"> {
  exchanges: string[]; countries: string[]; sectors: string[];
  exchange_count?: number; country_count?: number;
}
export interface SecuritySearch { items: Asset[]; total: number; page: number; page_size: number; coverage: Coverage }
export interface Job { id: string; kind: string; status: string; created_at: string; result: unknown; error: string | null }
export interface ScreenResult {
  strategy: string; asset_id: string; asset: Asset;
  status: "eligible" | "ineligible" | "insufficient_data";
  opportunity_score: number | null; risk_score: number | null; data_quality_score: number;
  portfolio_suitability_score: number | null; evidence: unknown[]; missing_fields: string[]; risks: string[];
  as_of: string; sources: unknown[]; methodology: unknown;
}
export interface ScreeningResponse { strategy: { id: string; name: string; description: string }; results: ScreenResult[]; coverage: Coverage; latest_run: string | null }
export interface ResearchReport {
  id: string; asset_id: string; created_at: string; provider?: string; model?: string;
  roles?: unknown; report?: unknown; evidence?: unknown; sources?: unknown[]; risks?: string[];
  [key: string]: unknown;
}
export interface ResearchResponse { items: ResearchReport[]; providers: { id: string; configured: boolean; model: string }[]; roles: string[] }
export interface JournalEntry {
  id: string; asset_id: string; created_at: string; thesis: string; risks: string[]; sources: unknown[];
  suggested_amount_gbp: string | null; opportunity_score: number | null; risk_score: number | null;
  price_at_analysis: string | null; price_currency: string | null; subsequent_performance: unknown; limitations: string[];
  kind?: "recommendation"; action?: string; ticker?: string; strategy?: string | null; proposed_amount_gbp?: string | null;
  decision?: string; decided_amount_gbp?: string | null; benchmark?: string;
  horizons?: Record<string, { status: string; price_return?: number; benchmark_return?: number | null; excess_return?: number | null; outcome?: string | null; evaluable_from?: string }>;
}
export interface JournalResponse { items: JournalEntry[]; summary: { by_strategy: Record<string, Record<string, { evaluated: number; favourable: number }>>; limitations: string[] } }
export interface Portfolio { id: string; name: string; currency: string }
export interface Transaction {
  id: string; kind: string; asset_id?: string | null; quantity?: string | null; price?: string | null;
  amount?: string | null; currency: string; occurred_at: string; notes?: string;
  fx_to_gbp?: string | null; fee_gbp?: string | null;
}
export interface PortfolioSummary {
  portfolio_id: string; cash_gbp: string; total_invested_gbp: string; cost_basis_gbp: string;
  realised_pnl_gbp: string; unrealised_pnl_gbp: string | null; market_value_gbp: string | null; total_value_gbp: string | null;
  holdings: { asset_id: string; ticker: string; quantity: string; cost_basis_gbp: string; market_value_gbp: string | null; unrealised_pnl_gbp: string | null; currency: string }[];
  allocation: Record<string, number | string>; limitations: string[];
}
export type PlanAction = "BUY" | "ACCUMULATE" | "HOLD" | "REDUCE" | "EXIT" | "WATCH" | "WAIT";
export interface PlanDecision {
  id: string; decision: "approve" | "reject" | "modify"; amount_gbp: string; note: string;
  decided_at: string; executed: false; limitation: string;
}
export interface PlanItem {
  id: string; plan_id: string; action: PlanAction; created_at: string;
  asset_id: string | null; ticker: string | null; name?: string | null; exchange?: string | null;
  category: string; amount_gbp: string; strategy?: string | null; strategy_name?: string | null;
  price?: string | null; price_currency?: string | null; price_as_of?: string | null; price_source?: string | null;
  scores?: Record<string, number | null>; thesis?: string | null; valuation_assessment?: string | null;
  risks?: string[]; evidence?: { metric: string; value: number; passed: boolean; required?: boolean }[];
  sources?: { source?: string; url?: string | null; as_of?: string | null }[];
  eligibility?: { status: string; reasons: string[]; tiers: Record<string, boolean | null> } | null;
  estimated_costs?: Record<string, string>; estimated_units?: string | null;
  portfolio_impact?: Record<string, number | string | null>; alternatives?: { ticker: string; composite_score: number; why_not_preferred: string }[];
  confidence_limitations?: string[]; stability?: string; selection?: string; why_not_selected?: string;
  reasons?: string[]; thesis_status?: string; decision?: PlanDecision | null;
}
export interface PlanCategory { category: string; target_pct: number; current_gbp: string; budget_gbp: string; planned_gbp: string; after_pct: number | null }
export interface GoalImpact { goal_id: number; name: string; projected_value_gbp: string; shortfall_gbp: string; required_monthly_gbp: string | null; on_track: boolean; assumed_annual_return: number }
export interface Plan {
  id: string; version: number; created_at: string; trigger: string; kind: "initial" | "rebalance";
  budget_gbp: string; total_value_gbp: string; purchases_gbp: string; estimated_costs_gbp: string;
  cash_retained_gbp: string; reserve_gbp: string; partial: boolean; requires_approval: true;
  funding: { new_contribution_gbp: string; existing_cash_gbp: string; available_gbp: string; contribution_already_deposited: boolean };
  items: PlanItem[]; categories: PlanCategory[]; changes_from_previous: string[];
  validation: { passed: boolean; violations: string[] };
  universe: { screened_assets: number; admitted_candidates: number; rejected_after_screen: number; status_counts: Record<string, number> };
  rejections: { ticker: string | null; strategy: string; reason: string }[];
  goal_impact: GoalImpact[]; limitations: string[]; method: string;
}
export interface PlanSummary { id: string; version: number; created_at: string; trigger: string; budget_gbp: string; purchases_gbp: string; cash_retained_gbp: string; recommendations: number; partial: boolean }
export interface Alert {
  id: string; kind: string; severity: "info" | "low" | "medium" | "high"; asset_id: string | null; ticker: string | null; name?: string | null;
  created_at: string; status: string; urgent: boolean; what_changed: string; why_it_matters: string;
  evidence: { source?: string; as_of?: string | null }[]; upside_downside: string; next_step: string; consider_for_next_contribution: boolean;
}
export interface ResearchCandidate { asset_id: string; ticker: string | null; strategy: string; detected_at: string; opportunity_score: number | null; risk_score: number | null; admissible: boolean; rejection_reason: string | null; would_be_funded_next_plan: boolean; composite_score: number | null }
export interface RadarResponse { alerts: Alert[]; candidates: ResearchCandidate[]; last_run: Job | null }
export interface Pipeline {
  job_backend: string; market_data_mode: string; latest_fx_date: string | null; latest_live_screen: string | null;
  workflows: Record<string, { latest: (Job & { completed_at?: string | null }) | null; last_success_at: string | null }>;
  counts: Record<string, number>;
  providers: { source: string; last_successful_update: string; validation_status: string; mode: string }[];
}
export interface GoalScenario { annual_return: number; projected_value_gbp: string; of_which_contributions_gbp: string; of_which_growth_gbp: string; shortfall_gbp: string; required_monthly_gbp: string | null; required_increase_gbp: string | null; with_contribution_growth: { annual_contribution_growth: number; projected_value_gbp: string; shortfall_gbp: string } }
export interface GoalIntelligence {
  goal_id: number; name: string; target_gbp: string; target_date: string; months_remaining: number;
  progress: { basis: string; current_value_gbp: string; contributions_to_date_gbp: string | null; investment_gains_gbp: string | null; progress_pct: number | null };
  monthly_budget_gbp: string; scenarios: Record<"conservative" | "base" | "optimistic", GoalScenario>;
  achievable_in_base_case: boolean; inflation: { assumed_annual_inflation: number; target_in_future_pounds_gbp: string; note: string }; assumptions: string[];
}
export interface Simulation {
  goal_id: number; paths: { month: number; p10: string | number; p50: string | number; p90: string | number; contributed_gbp: string | number }[];
  probability_of_target: number; real_target_gbp: string; assumptions: string[]; seed: number;
}
