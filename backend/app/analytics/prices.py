"""Polars price indicators. Ratios use float; authoritative prices remain Decimal.

Windows count observations, not calendar days. These are descriptive price-only
statistics, excluding dividends, fees and FX; they do not predict future returns.
"""

import math
from collections.abc import Sequence
from typing import Any

import polars as pl

from backend.app.integrations.schemas import PriceBar


def price_frame(bars: Sequence[PriceBar]) -> pl.DataFrame:
    dates = [bar.date for bar in bars]
    if len(dates) != len(set(dates)):
        raise ValueError("Duplicate price dates must be resolved at ingestion")
    if not bars:
        return pl.DataFrame(schema={"date": pl.Date, "close": pl.Decimal(38, 10)})
    return pl.DataFrame(
        [{"date": bar.date, "close": bar.close} for bar in bars],
        schema_overrides={"date": pl.Date},
    ).sort("date")


def indicators(bars: Sequence[PriceBar], annualization: int = 252) -> pl.DataFrame:
    if not 1 <= annualization <= 366:
        raise ValueError("Annualization must be an explicit number of observations per year")
    prices = price_frame(bars)
    if prices.is_empty():
        return prices
    frame = (
        prices.lazy()
        .with_row_index("_row")
        .with_columns(pl.col("close").cast(pl.Float64).alias("_price"))
        .with_columns(
            pl.when(pl.col("_price").shift(1) > 0)
            .then(pl.col("_price") / pl.col("_price").shift(1) - 1)
            .otherwise(None)
            .alias("return"),
            pl.col("_price").diff().alias("_delta"),
            *[
                pl.col("_price").rolling_mean(window_size=n, min_samples=n).alias(f"sma{n}")
                for n in (20, 50, 200)
            ],
            pl.col("_price").ewm_mean(span=12, adjust=False, min_samples=12).alias("_ema12"),
            pl.col("_price").ewm_mean(span=26, adjust=False, min_samples=26).alias("_ema26"),
            pl.when(pl.col("_price").shift(20) > 0)
            .then(pl.col("_price") / pl.col("_price").shift(20) - 1)
            .otherwise(None)
            .alias("momentum_20"),
            pl.when(pl.col("_price").cum_max() > 0)
            .then(pl.col("_price") / pl.col("_price").cum_max() - 1)
            .otherwise(None)
            .alias("drawdown"),
        )
        .with_columns(
            pl.col("_delta").clip(lower_bound=0).alias("_gain"),
            (-pl.col("_delta")).clip(lower_bound=0).alias("_loss"),
            (pl.col("_ema12") - pl.col("_ema26")).alias("macd"),
            (
                pl.col("return").rolling_std(20, min_samples=20, ddof=1) * math.sqrt(annualization)
            ).alias("annualized_volatility_20"),
        )
        .with_columns(
            *[
                pl.when(pl.col("_row") == 14)
                .then(pl.col(f"_{name}").rolling_mean(14, min_samples=14))
                .when(pl.col("_row") > 14)
                .then(pl.col(f"_{name}"))
                .otherwise(None)
                .ewm_mean(alpha=1 / 14, adjust=False, ignore_nulls=True)
                .alias(f"_avg_{name}")
                for name in ("gain", "loss")
            ],
            pl.col("macd")
            .ewm_mean(span=9, adjust=False, min_samples=9, ignore_nulls=True)
            .alias("macd_signal"),
        )
        .with_columns(
            pl.when((pl.col("_avg_gain") == 0) & (pl.col("_avg_loss") == 0))
            .then(50.0)
            .when(pl.col("_avg_loss") == 0)
            .then(100.0)
            .otherwise(100 - 100 / (1 + pl.col("_avg_gain") / pl.col("_avg_loss")))
            .alias("rsi14"),
            (pl.col("macd") - pl.col("macd_signal")).alias("macd_histogram"),
        )
    )
    return frame.select(pl.exclude("^_.*$")).collect()


def summarize_prices(bars: Sequence[PriceBar], annualization: int = 252) -> dict[str, Any]:
    frame = indicators(bars, annualization)
    metrics = (
        "sma20",
        "sma50",
        "sma200",
        "rsi14",
        "macd",
        "macd_signal",
        "macd_histogram",
        "momentum_20",
        "annualized_volatility_20",
    )
    result: dict[str, Any] = {key: None for key in metrics}
    result.update(
        observations=frame.height,
        as_of=None,
        latest_close=None,
        max_drawdown=None,
        total_price_return=None,
        annualization=annualization,
    )
    if not frame.is_empty():
        row = frame.row(-1, named=True)
        result.update({key: row[key] for key in metrics})
        result.update(
            as_of=row["date"].isoformat(),
            latest_close=str(row["close"]),
            max_drawdown=frame["drawdown"].min(),
        )
        first = float(frame["close"][0])
        result["total_price_return"] = float(frame["close"][-1]) / first - 1 if first > 0 else None
    result["limitations"] = [
        "Price-only statistics exclude dividends, fees and FX; they are not forecasts.",
        "Windows count available observations; missing dates are not filled.",
        "RSI uses Wilder smoothing seeded with the first 14 price changes; flat RSI is 50.",
        "Volatility is sample standard deviation of simple returns, scaled by sqrt(annualization).",
        "EMA uses recursive first-observation initialization; MACD requires a 26+9 warm-up.",
    ]
    return result


def relative_strength(
    bars: Sequence[PriceBar], benchmark: Sequence[PriceBar], lookback: int = 20
) -> float | None:
    if lookback < 1:
        raise ValueError("Lookback must be positive")
    aligned = (
        price_frame(bars)
        .join(price_frame(benchmark).rename({"close": "benchmark"}), on="date", how="inner")
        .sort("date")
    )
    if aligned.height <= lookback:
        return None
    sample = aligned.tail(lookback + 1)
    start, end = sample.row(0, named=True), sample.row(-1, named=True)
    if min(start["close"], start["benchmark"], end["benchmark"]) <= 0:
        return None
    return float((end["close"] / start["close"]) / (end["benchmark"] / start["benchmark"]) - 1)
