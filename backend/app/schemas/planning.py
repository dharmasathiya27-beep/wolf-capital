from datetime import date
from decimal import Decimal
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.app.engine.eligibility import BrokerProfile, Restrictions

Money = Annotated[
    Decimal, Field(ge=0, le=Decimal("1000000000000"), max_digits=18, decimal_places=2)
]
DEFAULT_ALLOCATION = {
    "wealth_builder": 50.0,
    "growth": 20.0,
    "multibagger": 20.0,
    "crypto": 5.0,
    "cash": 5.0,
}


class RiskLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    maximum_position_pct: float = Field(default=10, gt=0, le=100, allow_inf_nan=False)
    maximum_sector_pct: float = Field(default=35, gt=0, le=100, allow_inf_nan=False)
    maximum_speculative_pct: float = Field(default=10, ge=0, le=100, allow_inf_nan=False)
    minimum_cash_pct: float = Field(default=5, ge=0, le=100, allow_inf_nan=False)
    minimum_opportunity_score: float = Field(default=70, ge=0, le=100, allow_inf_nan=False)
    maximum_risk_score: float = Field(default=50, ge=0, le=100, allow_inf_nan=False)
    estimated_trade_fee_gbp: Money = Decimal("1.00")
    # Added by the Level 3 engines. New fields default to conservative values; existing
    # owner-approved values above are never changed automatically.
    maximum_fund_position_pct: float = Field(default=50, gt=0, le=100, allow_inf_nan=False)
    maximum_crypto_pct: float = Field(default=10, ge=0, le=100, allow_inf_nan=False)
    maximum_turnover_pct: float = Field(default=10, ge=0, le=100, allow_inf_nan=False)
    minimum_liquidity_gbp: Money = Decimal("100000")
    minimum_data_quality: float = Field(default=60, ge=0, le=100, allow_inf_nan=False)
    maximum_positions_per_category: int = Field(default=3, ge=1, le=20)
    minimum_position_gbp: Money = Decimal("25")
    maximum_fee_pct: float = Field(default=3, ge=0, le=100, allow_inf_nan=False)
    switch_threshold: float = Field(default=15, ge=0, le=100, allow_inf_nan=False)
    maximum_price_age_hours: int = Field(default=96, ge=1, le=24 * 30)
    maximum_screening_age_days: int = Field(default=8, ge=1, le=90)


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    monthly_budget_gbp: Money | None = None
    allocation: dict[str, float] | None = None
    risk_limits: RiskLimits | None = None
    broker: BrokerProfile | None = None
    restrictions: Restrictions | None = None

    @model_validator(mode="after")
    def valid_allocation(self) -> Self:
        if self.allocation is not None:
            if set(self.allocation) != set(DEFAULT_ALLOCATION):
                raise ValueError("Allocation must contain all five investment categories")
            values = list(self.allocation.values())
            if not all(0 <= value <= 100 for value in values):
                raise ValueError("Allocation percentages must be finite and between 0 and 100")
            if abs(sum(values) - 100) > 0.000001:
                raise ValueError("Allocation percentages must total 100")
        if "monthly_budget_gbp" in self.model_fields_set and self.monthly_budget_gbp is None:
            raise ValueError("Monthly budget cannot be null")
        if "allocation" in self.model_fields_set and self.allocation is None:
            raise ValueError("Allocation cannot be null")
        for name in ("risk_limits", "broker", "restrictions"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class SettingsResponse(BaseModel):
    monthly_budget_gbp: Decimal
    currency: str = "GBP"
    allocation: dict[str, float]
    risk_limits: RiskLimits = Field(default_factory=RiskLimits)
    broker: BrokerProfile = Field(default_factory=BrokerProfile)
    restrictions: Restrictions = Field(default_factory=Restrictions)
    replan_job: dict[str, object] | None = None
    providers: list[dict[str, object]] = Field(default_factory=list)
    schedules: dict[str, str] = Field(default_factory=dict)


class GoalCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120)
    target_gbp: Annotated[Decimal, Field(gt=0, le=Decimal("1000000000000"), decimal_places=2)]
    target_date: date = Field(ge=date(2000, 1, 1), le=date(2100, 12, 31))
    current_value_gbp: Money = Decimal("0")
    annual_return: Decimal = Field(
        default=Decimal("0.05"), ge=Decimal("-0.95"), le=1, decimal_places=6
    )


class GoalUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    target_gbp: Decimal | None = Field(
        default=None, gt=0, le=Decimal("1000000000000"), decimal_places=2
    )
    target_date: date | None = Field(default=None, ge=date(2000, 1, 1), le=date(2100, 12, 31))
    current_value_gbp: Money | None = None
    annual_return: Decimal | None = Field(default=None, ge=Decimal("-0.95"), le=1, decimal_places=6)

    @model_validator(mode="after")
    def reject_nulls(self) -> Self:
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Goal fields cannot be null")
        return self


class GoalResponse(BaseModel):
    id: int
    name: str
    target_gbp: Decimal
    target_date: date
    current_value_gbp: Decimal
    annual_return: float
    progress_pct: float
    months_remaining: int
    required_monthly_gbp: Decimal | None
    projected_value_gbp: Decimal
    shortfall_gbp: Decimal
    contributions_gbp: Decimal
    assumptions: list[str]
