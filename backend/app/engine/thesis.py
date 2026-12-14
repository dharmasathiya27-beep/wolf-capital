"""Deterministic thesis health for held securities and human-readable evidence text."""

from typing import Any

from backend.app.engine.allocator import ThesisStatus
from backend.app.engine.scoring import number

CATEGORY_TIER = {
    "wealth_builder": "core",
    "growth": "growth",
    "multibagger": "high_risk",
    "crypto": "crypto",
}
STRATEGY_NAMES = {
    "wealth_builder": "Wealth Builder",
    "growth": "Growth Engine",
    "turnaround": "Turnaround Hunter",
    "emerging_growth": "Emerging Growth Hunter",
    "small_cap": "Undervalued Small-Cap Hunter",
    "moonshot": "Moonshot Hunter",
    "crypto": "Cryptocurrency Intelligence",
}
PERCENT_METRICS = {
    "revenue_growth",
    "earnings_growth",
    "fcf_growth",
    "operating_margin",
    "operating_margin_change",
    "gross_margin",
    "share_dilution",
    "debt_growth",
    "annualized_volatility_20",
    "max_drawdown",
    "momentum_20",
    "expense_ratio",
    "total_price_return",
    "fcf_yield",
}
LABELS = {
    "annualized_volatility_20": "20-day annualised volatility",
    "max_drawdown": "maximum drawdown in the observed window",
    "momentum_20": "20-observation momentum",
    "daily_turnover_gbp": "average daily turnover",
    "market_cap_gbp": "market capitalisation",
    "free_cash_flow": "free cash flow (reporting currency)",
    "free_cash_flow_gbp": "free cash flow",
    "cash_runway_months": "cash runway",
    "pe_ratio": "trailing P/E",
    "observations": "price observations",
}


def label(metric: str) -> str:
    return LABELS.get(metric, metric.replace("_", " "))


def show(metric: str, value: Any) -> str:
    amount = number(value)
    if amount is None:
        return "unavailable"
    if metric in PERCENT_METRICS:
        return f"{amount * 100:.1f}%"
    if metric.endswith("_gbp"):
        if abs(amount) >= 1e9:
            return f"£{amount / 1e9:.2f}bn"
        if abs(amount) >= 1e6:
            return f"£{amount / 1e6:.1f}m"
        return f"£{amount:,.0f}"
    if metric == "cash_runway_months":
        return "self-funding (capped)" if amount >= 600 else f"{amount:.0f} months"
    if metric == "free_cash_flow":
        return f"{amount / 1e6:,.0f}m"
    if metric == "observations":
        return f"{amount:.0f}"
    return f"{amount:.2f}"


def rule_text(item: dict[str, Any]) -> str:
    bounds = []
    if item.get("minimum") is not None:
        bounds.append(f"≥ {show(item['metric'], item['minimum'])}")
    if item.get("maximum") is not None:
        bounds.append(f"≤ {show(item['metric'], item['maximum'])}")
    return f"{label(item['metric'])} {show(item['metric'], item['value'])} ({' and '.join(bounds)})"


def thesis_text(result: dict[str, Any], name: str) -> str:
    passed = [rule_text(item) for item in result.get("evidence", []) if item["passed"]]
    failed = [rule_text(item) for item in result.get("evidence", []) if not item["passed"]]
    strategy = STRATEGY_NAMES.get(result["strategy"], result["strategy"])
    text = (
        f"{name} passes the {strategy} screen (v{result.get('strategy_version', 1)}) with "
        f"opportunity score {result.get('opportunity_score')}: " + "; ".join(passed[:5]) + "."
    )
    if failed:
        text += " Not met: " + "; ".join(failed[:3]) + "."
    return text


def valuation_text(result: dict[str, Any], asset_type: str) -> str:
    if asset_type == "crypto":
        return (
            "No intrinsic valuation metric applies; assessed only on liquidity, volatility, "
            "drawdown and momentum evidence."
        )
    checks = result.get("dimension_checks", {}).get("valuation", {})
    details = checks.get("checks", [])
    if asset_type == "etf":
        if not details:
            return "Fund cost evidence (expense ratio) is not recorded; valuation not assessed."
        return "Fund cost: " + "; ".join(
            f"{label(item['metric'])} {show(item['metric'], item['value'])}" for item in details
        )
    if not details:
        return "Valuation evidence unavailable (no P/E or free-cash-flow yield); not assessed."
    rendered = "; ".join(
        f"{label(item['metric'])} {show(item['metric'], item['value'])} "
        f"({'meets' if item['passed'] else 'fails'} {item['rule']})"
        for item in details
    )
    score = checks.get("score")
    return f"Valuation checklist {score if score is not None else 'n/a'}/100: {rendered}."


def assess_thesis(
    asset: dict[str, Any], results: list[dict[str, Any]]
) -> tuple[ThesisStatus, list[str]]:
    """Classify a holding's investment thesis from the latest screening evidence."""
    if asset.get("listing_status") in {"delisted", "suspended"}:
        return "broken", [f"Listing is {asset['listing_status']}."]
    if not results:
        return "unknown", ["No screening evidence is available for this holding."]
    metrics: dict[str, Any] = {}
    for result in results:
        for key, value in (result.get("metrics") or {}).items():
            if value is not None:
                metrics.setdefault(key, value)

    def metric(name: str) -> float | None:
        return number(metrics.get(name))

    runway, coverage = metric("cash_runway_months"), metric("interest_coverage")
    fcf, drawdown = metric("free_cash_flow_gbp"), metric("max_drawdown")
    severe = []
    if runway is not None and runway < 6:
        severe.append(f"Cash runway {runway:.0f} months is below six months.")
    if coverage is not None and coverage < 1 and fcf is not None and fcf < 0:
        severe.append("Operating income no longer covers interest and free cash flow is negative.")
    if drawdown is not None and drawdown < -0.7:
        severe.append(f"Price drawdown of {drawdown * 100:.0f}% in the observed window.")
    if severe:
        return "broken", severe
    warnings = []
    # (metric, threshold, flagged when "below"/"above", explanation)
    for name, threshold, direction, text in (
        ("revenue_growth", 0.0, "below", "Revenue is declining."),
        ("free_cash_flow_gbp", 0.0, "below", "Free cash flow is negative."),
        ("share_dilution", 0.15, "above", "Share count grew more than 15%."),
        ("debt_to_equity", 2.0, "above", "Debt-to-equity is above 2."),
        ("max_drawdown", -0.4, "below", "Drawdown deeper than 40%."),
    ):
        value = metric(name)
        if value is not None and (value < threshold if direction == "below" else value > threshold):
            warnings.append(text)
    worst_risk = max((number(r.get("risk_score")) or 0 for r in results), default=0)
    if len(warnings) >= 2 or worst_risk >= 60:
        return "deteriorating", warnings or [f"Risk checklist flags {worst_risk:.0f}% of checks."]
    if any(result.get("status") == "eligible" for result in results):
        return "intact", warnings
    return "weakening", warnings + [
        "No strategy currently rates this holding eligible (ineligible or insufficient data)."
    ]
