"""Separate, disclosed checklists for financial strength, growth and valuation.

Each score is the percentage of *available* checks that pass. A score is None when
fewer than two checks are available, so missing data never reads as a good or bad
score. Checks respect business type: equity valuation is not applied to ETFs or
crypto, and P/E is ignored for loss-making companies (it is undefined there).
These are heuristics, not calibrated probabilities or return forecasts.
"""

import math
from typing import Any

Check = tuple[str, str, float]  # (metric, operator, threshold)

FINANCIAL_STRENGTH: tuple[Check, ...] = (
    ("debt_to_equity", "<=", 1.0),
    ("interest_coverage", ">=", 4.0),
    ("free_cash_flow", ">", 0.0),
    ("operating_margin", ">=", 0.1),
    ("cash_runway_months", ">=", 24.0),
)
GROWTH: tuple[Check, ...] = (
    ("revenue_growth", ">=", 0.1),
    ("earnings_growth", ">=", 0.1),
    ("fcf_growth", ">=", 0.05),
    ("operating_margin_change", ">=", 0.0),
)
STOCK_VALUATION: tuple[Check, ...] = (
    ("pe_ratio", "<=", 25.0),
    ("pe_ratio", ">", 0.0),
    ("fcf_yield", ">=", 0.03),
)
FUND_VALUATION: tuple[Check, ...] = (("expense_ratio", "<=", 0.0025),)


def number(value: Any) -> float | None:
    try:
        result = float(value) if value is not None else None
    except (TypeError, ValueError, OverflowError):
        return None
    return result if result is not None and math.isfinite(result) else None


def checklist(values: dict[str, Any], checks: tuple[Check, ...]) -> dict[str, Any]:
    details: list[dict[str, Any]] = []
    for metric, operator, threshold in checks:
        value = number(values.get(metric))
        if value is None:
            continue
        passed = {
            "<=": value <= threshold,
            ">=": value >= threshold,
            ">": value > threshold,
            "<": value < threshold,
        }[operator]
        details.append(
            {"metric": metric, "value": value, "rule": f"{operator} {threshold}", "passed": passed}
        )
    score = (
        round(sum(item["passed"] for item in details) / len(details) * 100, 2)
        if len(details) >= 2
        else None
    )
    return {"score": score, "checks": details, "available": len(details), "total": len(checks)}


def dimension_scores(asset_type: str, values: dict[str, Any]) -> dict[str, Any]:
    enriched = dict(values)
    market_cap = number(values.get("market_cap_gbp"))
    fcf_gbp = number(values.get("free_cash_flow_gbp"))
    if market_cap and fcf_gbp is not None and market_cap > 0:
        enriched["fcf_yield"] = fcf_gbp / market_cap
    earnings = number(values.get("net_income"))
    if earnings is not None and earnings <= 0:
        enriched.pop("pe_ratio", None)  # P/E is undefined for loss-makers.
    if asset_type == "stock":
        return {
            "financial_strength": checklist(enriched, FINANCIAL_STRENGTH),
            "growth": checklist(enriched, GROWTH),
            "valuation": checklist(enriched, STOCK_VALUATION),
        }
    if asset_type == "etf":
        valuation = checklist(enriched, FUND_VALUATION)
        # A single cost check is informative for funds; report it without a score.
        return {
            "financial_strength": {"score": None, "checks": [], "available": 0, "total": 0},
            "growth": {"score": None, "checks": [], "available": 0, "total": 0},
            "valuation": valuation,
        }
    empty: dict[str, Any] = {"score": None, "checks": [], "available": 0, "total": 0}
    return {"financial_strength": empty, "growth": empty, "valuation": empty}
