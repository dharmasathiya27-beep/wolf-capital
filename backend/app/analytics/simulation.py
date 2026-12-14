"""Seeded monthly GBM scenarios. Simulation probabilities are assumption dependent."""

import math
from datetime import date
from decimal import Decimal
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from backend.app.analytics.goals import contribution_months
from backend.app.schemas.domain import GoalRecord


class SimulationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    annual_return: float = Field(default=0.05, ge=-0.95, le=1, allow_inf_nan=False)
    volatility: float = Field(default=0.15, ge=0, le=2, allow_inf_nan=False)
    inflation: float = Field(default=0.02, ge=-0.1, le=0.2, allow_inf_nan=False)
    annual_fee: float = Field(default=0.003, ge=0, le=0.1, allow_inf_nan=False)
    simulations: int = Field(default=1000, ge=100, le=5000)
    seed: int = Field(default=42, ge=0, le=4294967295)
    monthly_contribution_gbp: Decimal | None = Field(
        default=None, ge=0, le=Decimal("1000000000000"), decimal_places=2
    )


def simulate_goal(
    goal: GoalRecord, budget: Decimal, request: SimulationRequest, today: date
) -> dict[str, Any]:
    months = contribution_months(today, goal.target_date)
    contribution = (
        request.monthly_contribution_gbp if request.monthly_contribution_gbp is not None else budget
    )
    generator = np.random.default_rng(request.seed)
    values = np.full(request.simulations, float(goal.current_value_gbp), dtype=np.float64)
    paths = [
        {
            "month": 0,
            "p10": str(goal.current_value_gbp),
            "p50": str(goal.current_value_gbp),
            "p90": str(goal.current_value_gbp),
            "contributed_gbp": "0.00",
        }
    ]
    drift = (
        math.log1p(request.annual_return)
        + math.log1p(-request.annual_fee)
        - 0.5 * request.volatility**2
    ) / 12
    scale = request.volatility / math.sqrt(12)
    for month in range(1, months + 1):
        values = values * np.exp(generator.normal(drift, scale, size=request.simulations)) + float(
            contribution
        )
        p10, p50, p90 = np.quantile(values, [0.1, 0.5, 0.9])
        paths.append(
            {
                "month": month,
                "p10": f"{p10:.2f}",
                "p50": f"{p50:.2f}",
                "p90": f"{p90:.2f}",
                "contributed_gbp": str(contribution * month),
            }
        )
    purchasing_power = float(goal.target_gbp) / ((1 + request.inflation) ** (months / 12))
    inflated_target = float(goal.target_gbp) * (1 + request.inflation) ** (months / 12)
    return {
        "goal_id": goal.id,
        "paths": paths,
        "probability_of_target": float(np.mean(values >= float(goal.target_gbp))),
        "real_target_gbp": f"{purchasing_power:.2f}",
        "seed": request.seed,
        "inflation_adjusted_target_gbp": f"{inflated_target:.2f}",
        "probability_of_inflation_adjusted_target": float(
            np.mean(values >= float(goal.target_gbp) * (1 + request.inflation) ** (months / 12))
        ),
        "assumptions": [
            f"{request.simulations} seeded monthly lognormal paths; seed {request.seed}.",
            f"Annual mean-return parameter {request.annual_return:.2%}, "
            f"volatility {request.volatility:.2%}, annual fee {request.annual_fee:.2%}.",
            f"Inflation {request.inflation:.2%}; real target is the nominal target's "
            "purchasing power in today's pounds.",
            "Contributions occur at future month ends; the first partial "
            "month counts as a full model month.",
            "Percentiles and probabilities describe this model, not "
            "reliable forecasts or guaranteed returns.",
            "Normal log returns omit fat tails, structural change, "
            "bankruptcy, tax and unpredictable contribution changes.",
            "Opening balance is hypothetical; recorded portfolio "
            "contributions are reported separately.",
        ],
    }
