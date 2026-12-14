from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

Positive = Annotated[Decimal, Field(gt=0, le=Decimal("1000000000000"), decimal_places=10)]
Amount = Annotated[Decimal, Field(ge=0, le=Decimal("1000000000000"), decimal_places=2)]


class PortfolioCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=100)


class TransactionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Literal["buy", "sell", "dividend", "deposit", "withdrawal", "fee", "split"]
    asset_id: str | None = Field(default=None, max_length=100)
    quantity: Positive | None = None
    price: Positive | None = None
    amount: Amount | None = None
    currency: str = Field(default="GBP", pattern=r"^[A-Z]{3}$")
    fx_to_gbp: Positive | None = None
    fee_gbp: Amount = Decimal("0")
    occurred_at: AwareDatetime
    idempotency_key: str = Field(min_length=1, max_length=120)
    notes: str = Field(default="", max_length=1000)
    category: Literal["wealth_builder", "growth", "multibagger", "crypto", "cash"] | None = None

    @field_validator("occurred_at")
    @classmethod
    def actual_time(cls, value: datetime) -> datetime:
        if value > datetime.now(UTC):
            raise ValueError("Future transactions are not actual portfolio cash flows")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def consistent_event(self) -> Self:
        if self.currency not in {"GBP", "GBX"} and self.fx_to_gbp is None:
            raise ValueError("Foreign transactions require observed GBP per currency unit")
        if self.currency in {"GBP", "GBX"} and self.fx_to_gbp is not None:
            raise ValueError("GBP and GBX use automatic unit conversion; omit FX")
        if self.kind in {"buy", "sell"}:
            if (
                not self.asset_id
                or self.quantity is None
                or self.price is None
                or self.amount is not None
            ):
                raise ValueError("Trades require asset, quantity and unit price; omit amount")
        elif self.kind == "split":
            if (
                not self.asset_id
                or self.quantity is None
                or self.price is not None
                or self.amount is not None
                or self.fee_gbp
            ):
                raise ValueError("Splits require asset and split factor only")
        elif self.amount is None or self.quantity is not None or self.price is not None:
            raise ValueError("Cash events require amount and no quantity or unit price")
        if self.kind not in {"buy", "sell"} and self.fee_gbp:
            raise ValueError("Only trades carry fee_gbp; record other fees as fee events")
        return self
