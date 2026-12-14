"""Provider-neutral, validated observations. Prices retain their source units."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

Money = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
FiniteNumber = Annotated[float, Field(allow_inf_nan=False)]
Period = Literal["1mo", "3mo", "6mo", "1y"]
DataMode = Literal["live", "fixture"]
PERIOD_DAYS: dict[Period, int] = {"1mo": 30, "3mo": 90, "6mo": 180, "1y": 365}


class Quote(BaseModel):
    model_config = ConfigDict(extra="forbid")

    price: Money | None
    currency: str
    as_of: AwareDatetime
    retrieved_at: AwareDatetime
    source: str
    source_url: str
    market_cap: Money | None = None
    market_cap_currency: str | None = None
    pe_ratio: FiniteNumber | None = None
    dividend_yield: (
        Annotated[
            float,
            Field(ge=0, allow_inf_nan=False, description="Trailing annual yield as a fraction"),
        ]
        | None
    ) = None
    volume: Annotated[int, Field(ge=0)] | None = None
    volume_unit: str = "shares"
    # Provider classification (reference metadata, not an observation); None if absent.
    sector: str | None = Field(default=None, max_length=80)
    industry: str | None = Field(default=None, max_length=120)

    @field_validator("currency", "market_cap_currency")
    @classmethod
    def normalize_currency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        # Yahoo uses GBp and GBX for British pence. Never relabel pence as pounds.
        if value in {"GBp", "GBX", "GBx"}:
            return "GBX"
        normalized = value.upper()
        if len(normalized) != 3 or not normalized.isalpha():
            raise ValueError("currency must be a three-letter code")
        return normalized

    @model_validator(mode="after")
    def validate_observation_time(self) -> "Quote":
        if self.as_of > self.retrieved_at + timedelta(minutes=5):
            raise ValueError("quote observation timestamp is after retrieval")
        return self


class PriceBar(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    open: Money | None = None
    high: Money | None = None
    low: Money | None = None
    close: Money
    volume: Annotated[int, Field(ge=0)] | None = None

    @model_validator(mode="after")
    def validate_range(self) -> "PriceBar":
        if self.high is not None and self.low is not None and self.high < self.low:
            raise ValueError("high must not be below low")
        for value in (self.open, self.close):
            if value is not None and self.high is not None and value > self.high:
                raise ValueError("open and close must not exceed high")
            if value is not None and self.low is not None and value < self.low:
                raise ValueError("open and close must not be below low")
        return self


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quote: Quote
    history: list[PriceBar]
    warnings: list[str] = Field(default_factory=list)
    mode: DataMode
    history_basis: str

    @field_validator("history")
    @classmethod
    def validate_history(cls, value: list[PriceBar]) -> list[PriceBar]:
        dates = [bar.date for bar in value]
        if not dates:
            raise ValueError("provider returned no historical observations")
        if dates != sorted(set(dates)):
            raise ValueError("history dates must be unique and ascending")
        return value

    @model_validator(mode="after")
    def validate_history_time(self) -> "Snapshot":
        # Daily bars have a local exchange date but no timezone in this normalized shape.
        # Allow one calendar day for exchanges ahead of UTC; reject later future dates.
        latest_allowed = self.quote.retrieved_at.astimezone(UTC).date() + timedelta(days=1)
        if self.history[-1].date > latest_allowed:
            raise ValueError("history contains future observations")
        return self


def utc_now() -> datetime:
    return datetime.now(UTC)
