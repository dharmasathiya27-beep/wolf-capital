"""Walk-forward strategy evaluation on stored price history, without look-ahead.

At each rebalance date the screen sees only bars dated on or before that date (history
is truncated before evaluation, and the quote is rebuilt from the last visible bar).
Fundamentals are excluded unless supplied with filing-date availability, so strategies
that require fundamentals are reported as untestable rather than silently approximated.
Selected securities are equal-weighted, held until the next rebalance, and charged a
round-trip cost in basis points on turnover. Survivorship bias remains: the universe is
today's catalogue, which is disclosed in the result.
"""

import math
from datetime import UTC, date, datetime, time
from typing import Any

import numpy as np

from backend.app.integrations import AssetDefinition, Snapshot
from backend.app.screeners import STRATEGIES, evaluate


def visible(snapshot: Snapshot, cutoff: date) -> Snapshot | None:
    bars = [bar for bar in snapshot.history if bar.date <= cutoff]
    if not bars:
        return None
    moment = datetime.combine(cutoff, time(21, 0), tzinfo=UTC)
    quote = snapshot.quote.model_copy(
        update={
            "price": bars[-1].close,
            "as_of": moment,
            "retrieved_at": moment,
            "pe_ratio": None,
            "market_cap": None,
        }
    )
    return snapshot.model_copy(update={"history": bars, "quote": quote})


def close_on(snapshot: Snapshot, day: date) -> float | None:
    eligible = [bar for bar in snapshot.history if bar.date <= day]
    return float(eligible[-1].close) if eligible else None


def performance(returns: list[float], periods_per_year: float) -> dict[str, float | None]:
    if not returns:
        return dict.fromkeys(
            ("total_return", "cagr", "volatility", "sharpe", "sortino", "max_drawdown")
        )
    series = np.array(returns, dtype=np.float64)
    wealth = np.cumprod(1 + series)
    years = len(series) / periods_per_year
    mean, std = float(series.mean()), float(series.std(ddof=1)) if len(series) > 1 else 0.0
    downside = series[series < 0]
    down = float(np.sqrt(np.mean(downside**2))) if len(downside) else 0.0
    peaks = np.maximum.accumulate(wealth)
    return {
        "total_return": float(wealth[-1] - 1),
        "cagr": float(wealth[-1] ** (1 / years) - 1) if years > 0 and wealth[-1] > 0 else None,
        "volatility": std * math.sqrt(periods_per_year) if std else None,
        # Risk-free rate assumed zero; disclosed in limitations.
        "sharpe": mean / std * math.sqrt(periods_per_year) if std else None,
        "sortino": mean / down * math.sqrt(periods_per_year) if down else None,
        "max_drawdown": float((wealth / peaks - 1).min()),
    }


def run_backtest(
    strategy: str,
    universe: list[tuple[AssetDefinition, Snapshot]],
    benchmark: Snapshot | None,
    rebalance_dates: list[date],
    cost_bps: float = 30.0,
    minimum_history: int = 60,
) -> dict[str, Any]:
    if strategy not in STRATEGIES:
        raise ValueError("Unknown strategy")
    if len(rebalance_dates) < 2:
        raise ValueError("At least two rebalance dates are required")
    rebalance_dates = sorted(rebalance_dates)
    gap_days = (rebalance_dates[-1] - rebalance_dates[0]).days / (len(rebalance_dates) - 1)
    periods_per_year = 365.25 / gap_days
    returns, benchmark_returns, turnovers, decisions = [], [], [], []
    held: set[str] = set()
    for start, end in zip(rebalance_dates, rebalance_dates[1:], strict=False):
        selected = []
        for asset, snapshot in universe:
            view = visible(snapshot, start)
            if view is None or len(view.history) < minimum_history:
                continue
            moment = datetime.combine(start, time(21, 0), tzinfo=UTC)
            result = evaluate(asset, view, None, strategy, as_of=moment)
            if result["status"] == "eligible":
                selected.append(asset.id)
        period = []
        for asset, snapshot in universe:
            if asset.id in selected:
                begin, finish = close_on(snapshot, start), close_on(snapshot, end)
                if begin and finish:
                    period.append(finish / begin - 1)
        new = set(selected)
        changed = len(new ^ held) / max(len(new | held), 1)
        turnovers.append(changed)
        gross = float(np.mean(period)) if period else 0.0  # No selection ⇒ cash at 0%.
        returns.append(gross - changed * cost_bps / 10_000)
        held = new
        if benchmark is not None:
            begin, finish = close_on(benchmark, start), close_on(benchmark, end)
            benchmark_returns.append(finish / begin - 1 if begin and finish else 0.0)
        decisions.append({"date": start.isoformat(), "selected": sorted(selected)})
    stats = performance(returns, periods_per_year)
    bench = performance(benchmark_returns, periods_per_year) if benchmark else None
    requires_fundamentals = bool(
        STRATEGIES[strategy]["required"]
        & {
            "revenue_growth",
            "operating_margin",
            "free_cash_flow",
            "operating_margin_change",
            "cash_runway_months",
            "market_cap_gbp",
        }
    )
    return {
        "strategy": strategy,
        "periods": len(returns),
        "rebalance_dates": [d.isoformat() for d in rebalance_dates],
        "cost_bps_per_round_trip": cost_bps,
        "metrics": stats,
        "benchmark_metrics": bench,
        "excess_total_return": (
            stats["total_return"] - bench["total_return"]
            if bench and stats["total_return"] is not None and bench["total_return"] is not None
            else None
        ),
        "average_turnover": float(np.mean(turnovers)) if turnovers else None,
        # Periods with no eligible security are held as cash at 0%; often a data warm-up
        # effect (e.g. a 200-observation requirement on one year of stored history).
        "cash_periods": sum(not row["selected"] for row in decisions),
        "decisions": decisions,
        "testable": not requires_fundamentals,
        "limitations": [
            "Price-only: fundamentals, P/E and market capitalisation are excluded because "
            "point-in-time values are not stored."
            + (
                " This strategy requires them, so its result is not meaningful."
                if requires_fundamentals
                else ""
            ),
            "Survivorship bias: the universe is today's catalogue; delisted securities are absent.",
            "Equal weights, close-to-close execution, zero risk-free rate, no FX or dividends.",
            "In-sample over a short window; not evidence of future performance.",
        ],
    }
