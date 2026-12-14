import calendar
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext

from backend.app.schemas.domain import GoalRecord
from backend.app.schemas.planning import GoalResponse


def contribution_months(today: date, target: date) -> int:
    """Count month-end deposits after today and on/before target (no deposit today)."""
    months = (target.year - today.year) * 12 + target.month - today.month
    if target.day == calendar.monthrange(target.year, target.month)[1]:
        months += 1
    if today.day == calendar.monthrange(today.year, today.month)[1]:
        months -= 1
    return max(0, months)


def project_goal(goal: GoalRecord, monthly_budget: Decimal, today: date) -> GoalResponse:
    # Dates are bounded to 2100 by input validation. Extra precision also supports
    # extreme stress scenarios without losing pennies or overflowing quantize.
    with localcontext() as context:
        context.prec = 64
        return _project_goal(goal, monthly_budget, today)


def _project_goal(goal: GoalRecord, monthly_budget: Decimal, today: date) -> GoalResponse:
    months = contribution_months(today, goal.target_date)
    annual_return = goal.annual_return
    monthly_rate = (1 + annual_return) ** (Decimal(1) / 12) - 1
    factor = (1 + annual_return) ** (Decimal(months) / 12)
    annuity = (factor - 1) / monthly_rate if monthly_rate else Decimal(months)
    value = goal.current_value_gbp * factor + monthly_budget * annuity
    needed = max(Decimal("0"), goal.target_gbp - goal.current_value_gbp * factor)
    required = needed / annuity if annuity else (Decimal("0") if needed == 0 else None)

    def money(value: Decimal) -> Decimal:
        return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    return GoalResponse(
        id=goal.id,
        name=goal.name,
        target_gbp=goal.target_gbp,
        target_date=goal.target_date,
        current_value_gbp=goal.current_value_gbp,
        annual_return=float(annual_return),
        progress_pct=float(goal.current_value_gbp / goal.target_gbp * 100),
        months_remaining=months,
        required_monthly_gbp=money(required) if required is not None else None,
        projected_value_gbp=money(value),
        shortfall_gbp=money(max(Decimal("0"), goal.target_gbp - value)),
        contributions_gbp=money(monthly_budget * months),
        assumptions=[
            "Opening balance is a hypothetical planning input, not a tracked portfolio valuation.",
            "Contributions occur at each month end after today through the target date.",
            "Each goal independently uses the entire monthly budget; goals are not additive.",
            f"Assumed effective annual return: {annual_return * 100}%; returns are not guaranteed.",
            "Nominal GBP, constant contributions; excludes inflation, taxes and fees.",
            "This deterministic scenario is not a probability estimate or a forecast.",
        ],
    )
