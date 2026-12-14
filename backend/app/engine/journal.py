"""Point-in-time evaluation of journaled recommendations, including failures.

For each horizon the start is the recommendation price; the end is the first stored
close on or after the horizon date, used only once that date has passed. Benchmarks use
the same dates. Returns are price-only in each security's quote currency: dividends,
FX, costs and taxes are excluded and disclosed. Nothing is deleted or hidden.
"""

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

HORIZONS = {"1m": 30, "3m": 91, "6m": 182, "1y": 365}
BENCHMARKS = {
    "wealth_builder": "vwrl-l",
    "growth": "vwrl-l",
    "multibagger": "vwrl-l",
    "crypto": "bitcoin",
}


def close_on_or_after(series: list[tuple[date, Decimal]], day: date) -> tuple[date, Decimal] | None:
    for observed, close in series:
        if observed >= day:
            return observed, close
    return None


def evaluate_entry(
    entry: dict[str, Any],
    series: list[tuple[date, Decimal]],
    benchmark: list[tuple[date, Decimal]],
    today: date,
) -> dict[str, Any]:
    created: datetime = entry["created_at"]
    start_day = created.date()
    start_price = entry.get("price_at_analysis")
    benchmark_start = close_on_or_after(benchmark, start_day)
    results = {}
    for name, days in HORIZONS.items():
        target = start_day + timedelta(days=days)
        if target > today:
            results[name] = {"status": "pending", "evaluable_from": target.isoformat()}
            continue
        end = close_on_or_after(series, target)
        if end is None or not start_price:
            results[name] = {"status": "no_data"}
            continue
        price_return = end[1] / Decimal(start_price) - 1
        row: dict[str, Any] = {
            "status": "evaluated",
            "end_date": end[0].isoformat(),
            "price_return": float(price_return),
            "benchmark_return": None,
            "excess_return": None,
        }
        benchmark_end = close_on_or_after(benchmark, target)
        if benchmark_start and benchmark_end and benchmark_start[1] > 0:
            benchmark_return = benchmark_end[1] / benchmark_start[1] - 1
            row["benchmark_return"] = float(benchmark_return)
            row["excess_return"] = float(price_return - benchmark_return)
        if entry.get("action") in {"REDUCE", "EXIT"}:
            # A sale recommendation succeeds when the security subsequently lags.
            row["outcome"] = (
                None
                if row["excess_return"] is None
                else "helpful"
                if row["excess_return"] < 0
                else "unhelpful"
            )
        else:
            row["outcome"] = (
                None
                if row["excess_return"] is None
                else "outperformed"
                if row["excess_return"] > 0
                else "underperformed"
            )
        results[name] = row
    return results


def summarise(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Hit rates by strategy and horizon across every evaluated entry, failures included."""
    table: dict[str, dict[str, dict[str, int]]] = {}
    for entry in entries:
        strategy = entry.get("strategy") or "unknown"
        for horizon, row in (entry.get("horizons") or {}).items():
            if row.get("status") != "evaluated" or row.get("outcome") is None:
                continue
            bucket = table.setdefault(strategy, {}).setdefault(
                horizon, {"evaluated": 0, "favourable": 0}
            )
            bucket["evaluated"] += 1
            bucket["favourable"] += int(row["outcome"] in {"outperformed", "helpful"})
    return {
        "by_strategy": table,
        "limitations": [
            "Price-only returns in quote currency; dividends, FX, costs and taxes excluded.",
            "Small samples are not evidence of skill; no statistical significance is claimed.",
        ],
    }
