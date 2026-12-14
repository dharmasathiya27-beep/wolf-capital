"""Comparable annual statement trends, using only evidence available as of a date."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import polars as pl

FIELDS = (
    "revenue",
    "net_income",
    "operating_income",
    "operating_cash_flow",
    "capex",
    "total_debt",
    "total_equity",
    "interest_expense",
    "cash",
    "gross_profit",
    "diluted_shares",
    "long_term_debt",
)


RUNWAY_CAP_MONTHS = 600.0


def analyze_fundamentals(
    records: list[dict[str, Any]], as_of: date | None = None
) -> dict[str, Any]:
    cutoff = as_of or datetime.now(UTC).date()
    normalized = []
    for record in records:
        end = date.fromisoformat(str(record["reporting_period"])[:10])
        available = date.fromisoformat(str(record["available_at"])[:10])
        if available > cutoff or end > available:
            continue
        if record.get("period_type") != "annual" or not record.get("currency"):
            continue
        row: dict[str, Any] = {
            "reporting_period": end,
            "available_at": available,
            "currency": record["currency"],
            "source": record.get("source"),
        }
        for field in FIELDS:
            value = record.get(field)
            number = Decimal(str(value)) if value is not None else None
            if number is not None and not number.is_finite():
                raise ValueError("Financial evidence must contain finite values")
            row[field] = number
        normalized.append(row)
    keys = (
        "revenue_growth",
        "earnings_growth",
        "fcf_growth",
        "operating_margin",
        "operating_margin_change",
        "debt_to_equity",
        "interest_coverage",
        "free_cash_flow",
        "cash",
        "total_debt",
        "gross_margin",
        "share_dilution",
        "debt_growth",
        "cash_runway_months",
    )
    result: dict[str, Any] = dict.fromkeys(keys)
    result.update(
        reporting_period=None,
        available_at=None,
        currency=None,
        source=None,
        limitations=["Annual comparable periods only; latest restatements known by cutoff."],
    )
    if not normalized:
        result["missing_fields"] = list(keys)
        return result
    frame = (
        pl.DataFrame(normalized, infer_schema_length=None)
        .sort(["reporting_period", "available_at"])
        .unique(subset=["reporting_period", "currency"], keep="last", maintain_order=True)
    )
    latest = frame.row(-1, named=True)
    same_currency = frame.filter(pl.col("currency") == latest["currency"])
    rows = same_currency.rows(named=True)
    previous = rows[-2] if len(rows) > 1 else None
    if (
        previous
        and not 330 <= (latest["reporting_period"] - previous["reporting_period"]).days <= 400
    ):
        previous = None
        result["limitations"].append("Previous year is not comparable; growth remains unavailable.")

    def ratio(numerator: Any, denominator: Any) -> float | None:
        return (
            float(numerator / denominator)
            if numerator is not None and denominator is not None and denominator > 0
            else None
        )

    def fcf(row: dict[str, Any]) -> Decimal | None:
        operating, capex = row["operating_cash_flow"], row["capex"]
        return operating - abs(capex) if operating is not None and capex is not None else None

    result["operating_margin"] = ratio(latest["operating_income"], latest["revenue"])
    previous_margin = ratio(previous["operating_income"], previous["revenue"]) if previous else None
    if result["operating_margin"] is not None and previous_margin is not None:
        result["operating_margin_change"] = result["operating_margin"] - previous_margin
    result["debt_to_equity"] = ratio(latest["total_debt"], latest["total_equity"])
    result["interest_coverage"] = ratio(latest["operating_income"], latest["interest_expense"])
    for field, key in (("revenue", "revenue_growth"), ("net_income", "earnings_growth")):
        value = ratio(latest[field], previous[field]) if previous else None
        result[key] = value - 1 if value is not None else None
    cash_flow = fcf(latest)
    previous_fcf = fcf(previous) if previous else None
    growth = ratio(cash_flow, previous_fcf)
    result["fcf_growth"] = growth - 1 if growth is not None else None
    result["gross_margin"] = ratio(latest["gross_profit"], latest["revenue"])
    dilution = ratio(latest["diluted_shares"], previous["diluted_shares"]) if previous else None
    result["share_dilution"] = dilution - 1 if dilution is not None else None
    debt = ratio(latest["long_term_debt"], previous["long_term_debt"]) if previous else None
    result["debt_growth"] = debt - 1 if debt is not None else None
    if cash_flow is not None and latest["cash"] is not None:
        if cash_flow >= 0:
            # Definitional cap, not an estimate: non-negative FCF does not consume cash.
            result["cash_runway_months"] = RUNWAY_CAP_MONTHS
            result["limitations"].append(
                f"Cash runway is capped at {RUNWAY_CAP_MONTHS} months when free cash flow "
                "is non-negative."
            )
        else:
            result["cash_runway_months"] = float(latest["cash"] / (-cash_flow / 12))
    result.update(
        free_cash_flow=str(cash_flow) if cash_flow is not None else None,
        cash=str(latest["cash"]) if latest["cash"] is not None else None,
        total_debt=str(latest["total_debt"]) if latest["total_debt"] is not None else None,
        reporting_period=latest["reporting_period"].isoformat(),
        available_at=latest["available_at"].isoformat(),
        currency=latest["currency"],
        source=latest["source"],
    )
    result["missing_fields"] = [key for key in keys if result[key] is None]
    return result
