from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from backend.app.analytics.currency import to_gbp
from backend.app.analytics.goals import contribution_months, project_goal
from backend.app.core.config import Settings
from backend.app.schemas.domain import GoalRecord as FinancialGoal


@pytest.mark.parametrize(
    ("currency", "amount", "rate", "expected"),
    [
        ("GBP", "123.45", None, "123.45"),
        ("GBX", "12345", None, "123.45"),
        ("GBp", "350.5", None, "3.505"),
        ("USD", "100", "0.79", "79"),
        ("EUR", "100", "0.85", "85"),
    ],
)
def test_currency_conversion(currency: str, amount: str, rate: str | None, expected: str) -> None:
    assert to_gbp(Decimal(amount), currency, Decimal(rate) if rate else None) == Decimal(expected)


def test_fx_must_be_observed_and_valid() -> None:
    for rate in (None, Decimal("-1"), Decimal("0"), Decimal("NaN")):
        with pytest.raises(ValueError):
            to_gbp(Decimal("100"), "USD", rate)


@pytest.mark.parametrize(
    ("today", "target", "expected"),
    [
        (date(2026, 12, 14), date(2028, 12, 31), 25),
        (date(2026, 12, 31), date(2028, 12, 31), 24),
        (date(2026, 12, 14), date(2026, 12, 31), 1),
        (date(2026, 12, 31), date(2026, 12, 31), 0),
        (date(2026, 12, 14), date(2027, 1, 15), 1),
        (date(2026, 12, 14), date(2026, 1, 31), 0),
        (date(2028, 2, 1), date(2028, 2, 29), 1),
    ],
)
def test_month_end_contribution_timing(today: date, target: date, expected: int) -> None:
    assert contribution_months(today, target) == expected


def goal(annual_return: str = "0") -> FinancialGoal:
    return FinancialGoal(
        id=1,
        name="Test",
        target_gbp=Decimal("10000"),
        target_date=date(2028, 12, 31),
        current_value_gbp=Decimal("1000"),
        annual_return=Decimal(annual_return),
    )


def test_zero_return_projection_and_required_contributions() -> None:
    result = project_goal(goal(), Decimal("400"), date(2026, 12, 31))
    assert result.months_remaining == 24
    assert result.projected_value_gbp == Decimal("10600.00")
    assert result.required_monthly_gbp == Decimal("375.00")
    assert result.contributions_gbp == Decimal("9600.00")
    assert result.shortfall_gbp == 0
    assert result.progress_pct == 10


def test_positive_and_negative_return_scenarios() -> None:
    positive = project_goal(goal("0.12"), Decimal("0"), date(2027, 12, 31))
    negative = project_goal(goal("-0.25"), Decimal("0"), date(2027, 12, 31))
    assert positive.projected_value_gbp == Decimal("1120.00")
    assert negative.projected_value_gbp == Decimal("750.00")
    assert negative.shortfall_gbp == Decimal("9250.00")


def test_past_target_has_no_implied_achievable_contribution() -> None:
    result = project_goal(goal(), Decimal("400"), date(2029, 1, 1))
    assert result.required_monthly_gbp is None
    assert result.projected_value_gbp == Decimal("1000.00")
    assert result.contributions_gbp == 0


def test_extreme_valid_scenario_remains_finite() -> None:
    stress = goal("1")
    stress.target_date = date(2100, 12, 31)
    stress.current_value_gbp = Decimal("1000000000000")
    result = project_goal(stress, Decimal("1000000000000"), date(2026, 12, 14))
    assert result.projected_value_gbp.is_finite()
    assert result.required_monthly_gbp == 0


def test_production_rejects_fixtures_and_wildcard_cors() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production", market_data_mode="fixture")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production", cors_origins=["*"])
