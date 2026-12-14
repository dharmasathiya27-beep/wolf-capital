"""Goal intelligence: tracked progress, return scenarios and contribution requirements.

Scenario returns are fixed, documented assumptions (not fitted to make a goal look
achievable): conservative 2 %, base = the owner's goal assumption, optimistic 8 %
nominal per year. Contributions are monthly at month end. Contributions are reported
separately from investment gains. Nothing here is a forecast or guarantee.
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Any

from backend.app.analytics.goals import contribution_months

SCENARIOS = {"conservative": Decimal("0.02"), "optimistic": Decimal("0.08")}


def money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def future_value(
    start: Decimal, monthly: Decimal, annual_return: Decimal, months: int, annual_growth: Decimal
) -> tuple[Decimal, Decimal]:
    """Value and total contributions; contributions step up by `annual_growth` each 12 months."""
    rate = (1 + annual_return) ** (Decimal(1) / 12) - 1
    value, contributed, payment = start, Decimal(0), monthly
    for month in range(1, months + 1):
        value = value * (1 + rate) + payment
        contributed += payment
        if month % 12 == 0:
            payment = payment * (1 + annual_growth)
    return value, contributed


def required_monthly(
    start: Decimal, target: Decimal, annual_return: Decimal, months: int
) -> Decimal:
    if months <= 0:
        return Decimal(0) if start >= target else Decimal("-1")
    rate = (1 + annual_return) ** (Decimal(1) / 12) - 1
    factor = (1 + rate) ** months
    annuity = (factor - 1) / rate if rate else Decimal(months)
    return max(Decimal(0), (target - start * factor) / annuity)


def goal_intelligence(
    goal: dict[str, Any],
    monthly_budget: Decimal,
    today: date,
    tracked_value: Decimal | None,
    contributions_to_date: Decimal | None,
    contribution_growth: Decimal = Decimal("0.10"),
    inflation: Decimal = Decimal("0.025"),
) -> dict[str, Any]:
    with localcontext() as context:
        context.prec = 50
        months = contribution_months(today, goal["target_date"])
        start = tracked_value if tracked_value is not None else goal["current_value_gbp"]
        target: Decimal = goal["target_gbp"]
        rates = {"conservative": SCENARIOS["conservative"], "base": goal["annual_return"]}
        rates["optimistic"] = SCENARIOS["optimistic"]
        scenarios = {}
        for name, rate in rates.items():
            value, contributed = future_value(start, monthly_budget, rate, months, Decimal(0))
            grown, grown_contributed = future_value(
                start, monthly_budget, rate, months, contribution_growth
            )
            need = required_monthly(start, target, rate, months)
            scenarios[name] = {
                "annual_return": float(rate),
                "projected_value_gbp": money(value),
                "of_which_contributions_gbp": money(contributed),
                "of_which_growth_gbp": money(value - start - contributed),
                "shortfall_gbp": money(max(Decimal(0), target - value)),
                "required_monthly_gbp": money(need) if need >= 0 else None,
                "required_increase_gbp": money(max(Decimal(0), need - monthly_budget))
                if need >= 0
                else None,
                "with_contribution_growth": {
                    "annual_contribution_growth": float(contribution_growth),
                    "projected_value_gbp": money(grown),
                    "of_which_contributions_gbp": money(grown_contributed),
                    "shortfall_gbp": money(max(Decimal(0), target - grown)),
                },
            }
        real_target = target * (1 + inflation) ** (Decimal(months) / 12)
        gains = (
            tracked_value - contributions_to_date
            if tracked_value is not None and contributions_to_date is not None
            else None
        )
        base = scenarios["base"]
        return {
            "goal_id": goal["id"],
            "name": goal["name"],
            "target_gbp": target,
            "target_date": goal["target_date"],
            "months_remaining": months,
            "progress": {
                "basis": "tracked portfolio ledger"
                if tracked_value is not None
                else ("owner-entered opening balance (no tracked portfolio value)"),
                "current_value_gbp": money(start),
                "contributions_to_date_gbp": contributions_to_date,
                "investment_gains_gbp": money(gains) if gains is not None else None,
                "progress_pct": float(start / target * 100) if target else None,
            },
            "monthly_budget_gbp": monthly_budget,
            "scenarios": scenarios,
            "achievable_in_base_case": base["shortfall_gbp"] == 0,
            "inflation": {
                "assumed_annual_inflation": float(inflation),
                "target_in_future_pounds_gbp": money(real_target),
                "note": "To keep today's purchasing power the nominal target would need to be "
                "this amount at the target date.",
            },
            "assumptions": [
                "Scenario returns are fixed assumptions: conservative 2%, base = goal setting, "
                "optimistic 8% nominal; none is a forecast.",
                "Contributions are made at each month end; growth scenario raises them yearly.",
                "Excludes taxes, fees and sequence-of-returns risk; see the Monte Carlo "
                "simulation for dispersion.",
            ],
        }
