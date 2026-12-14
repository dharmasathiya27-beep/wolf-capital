from datetime import date
from decimal import Decimal

from backend.app.analytics.goals import project_goal
from backend.app.analytics.simulation import SimulationRequest, simulate_goal
from backend.app.schemas.domain import GoalRecord


def test_zero_volatility_matches_deterministic_projection() -> None:
    goal = GoalRecord(
        id=1,
        name="Goal",
        target_gbp=Decimal("10000"),
        target_date=date(2028, 12, 31),
        current_value_gbp=Decimal("1000"),
        annual_return=Decimal("0.05"),
    )
    request = SimulationRequest(annual_return=0.05, volatility=0, annual_fee=0, inflation=0, seed=7)
    result = simulate_goal(goal, Decimal("400"), request, date(2026, 12, 31))
    deterministic = project_goal(goal, Decimal("400"), date(2026, 12, 31))
    assert Decimal(result["paths"][-1]["p50"]) == deterministic.projected_value_gbp
    assert result["paths"][-1]["p10"] == result["paths"][-1]["p90"]
    assert result["paths"][-1]["contributed_gbp"] == "9600"


def test_simulations_are_reproducible_and_inflation_is_disclosed() -> None:
    goal = GoalRecord(id=2, name="Goal", target_gbp=10000, target_date=date(2028, 12, 31))
    parameters = SimulationRequest(seed=42, inflation=0.03, annual_return=-0.05, volatility=0.3)
    first = simulate_goal(goal, Decimal("400"), parameters, date(2026, 12, 14))
    assert first == simulate_goal(goal, Decimal("400"), parameters, date(2026, 12, 14))
    assert 0 <= first["probability_of_target"] <= 1
    assert Decimal(first["real_target_gbp"]) < goal.target_gbp
    assert Decimal(first["inflation_adjusted_target_gbp"]) > goal.target_gbp
    assert first["assumptions"] and first["seed"] == 42
