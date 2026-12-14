"""Prototype Yahoo adapter using yfinance's documented client API.

Source: https://ranaroussi.github.io/yfinance/reference/api/yfinance.Ticker.html
Yahoo/yfinance data is intended for personal research; check licensing before reuse.
"""

import asyncio
import logging
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import quote

import polars as pl
import yfinance as yf
from pydantic import ValidationError

from .base import ProviderError, RateLimiter, with_retry
from .catalog import AssetDefinition
from .schemas import Period, PriceBar, Quote, Snapshot, utc_now

logger = logging.getLogger(__name__)


def text_or_none(value: Any, limit: int = 80) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()[:limit]


def decimal_or_none(value: Any, *, nonnegative: bool = True) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite() or (nonnegative and number < 0):
        return None
    return number


def float_or_none(value: Any, *, nonnegative: bool = False) -> float | None:
    number = decimal_or_none(value, nonnegative=nonnegative)
    if number is None:
        return None
    result = float(number)
    return result if math.isfinite(result) else None


def int_or_none(value: Any) -> int | None:
    number = decimal_or_none(value)
    return int(number) if number is not None and number == number.to_integral_value() else None


def timestamp_or_none(value: Any) -> datetime | None:
    number = float_or_none(value, nonnegative=True)
    if number is None:
        return None
    try:
        return datetime.fromtimestamp(number, UTC)
    except (ValueError, OverflowError, OSError):
        return None


class YahooProvider:
    def __init__(self, *, request_timeout: float = 10, operation_timeout: float = 45) -> None:
        self.request_timeout = request_timeout
        self.operation_timeout = operation_timeout
        self._limiter = RateLimiter(1.0)
        # Bounded workers keep synchronous yfinance calls away from the event loop.
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="market-yahoo")

    async def snapshot(self, asset: AssetDefinition, period: Period) -> Snapshot:
        async def fetch() -> Snapshot:
            await self._limiter.wait()
            future = asyncio.get_running_loop().run_in_executor(
                self._executor, self._fetch, asset, period
            )
            try:
                return await asyncio.wait_for(future, timeout=self.operation_timeout)
            except TimeoutError as exc:
                raise ProviderError("Yahoo Finance request timed out", retryable=True) from exc

        return await with_retry(fetch)

    def _fetch(self, asset: AssetDefinition, period: Period) -> Snapshot:
        ticker_name = f"{asset.ticker}-GBP" if asset.asset_type == "crypto" else asset.ticker
        try:
            ticker = yf.Ticker(ticker_name)
            third_party_frame = ticker.history(
                period=period,
                interval="1d",
                auto_adjust=False,
                actions=False,
                timeout=self.request_timeout,
            )
            # yfinance owns its Pandas dependency. Convert at the boundary; all
            # sorting, filtering, timestamp handling and analytics below use Polars.
            frame = (
                third_party_frame
                if isinstance(third_party_frame, pl.DataFrame)
                else pl.from_pandas(third_party_frame, include_index=True, nan_to_null=True)
            )
            if frame.is_empty():
                raise ProviderError("Yahoo Finance returned no historical prices", retryable=True)
            timestamp_column = next(
                (
                    name
                    for name, dtype in frame.schema.items()
                    if isinstance(dtype, pl.Datetime) or dtype == pl.Date
                ),
                None,
            )
            if timestamp_column is None:
                raise ProviderError("Yahoo Finance returned no dated observations")
            metadata = ticker.get_history_metadata() or {}
        except ProviderError:
            raise
        except Exception as exc:
            logger.warning("yahoo_history_failed", extra={"error_type": type(exc).__name__})
            raise ProviderError("Yahoo Finance is unavailable", retryable=True) from exc

        warnings = [
            "Yahoo Finance prototype data may be delayed; verify before investing.",
            "Historical Close uses auto_adjust=False; this is not a total-return series.",
        ]
        if asset.asset_type == "crypto":
            warnings.append(
                "Traded-unit crypto volume is unavailable; provider volume units are not verified."
            )
        try:
            info: dict[str, Any] = ticker.get_info() or {}
        except Exception as exc:
            info = {}
            logger.warning("yahoo_metrics_unavailable", extra={"error_type": type(exc).__name__})
            warnings.append(
                "Basic financial metrics could not be retrieved and remain unavailable."
            )

        history: dict[Any, PriceBar] = {}
        accepted_timestamp: datetime | None = None
        rejected = 0
        for row in frame.sort(timestamp_column).iter_rows(named=True):
            index = row[timestamp_column]
            close = decimal_or_none(row.get("Close"))
            if close is None:
                rejected += 1
                continue
            try:
                bar = PriceBar(
                    date=index.date() if isinstance(index, datetime) else index,
                    open=decimal_or_none(row.get("Open")),
                    high=decimal_or_none(row.get("High")),
                    low=decimal_or_none(row.get("Low")),
                    close=close,
                    volume=None if asset.asset_type == "crypto" else int_or_none(row.get("Volume")),
                )
            except (ValidationError, ValueError):
                rejected += 1
                continue
            history[bar.date] = bar
            accepted_timestamp = index if isinstance(index, datetime) else None
        if not history:
            raise ProviderError("Yahoo Finance returned no valid historical observations")
        if rejected:
            warnings.append(f"Rejected {rejected} invalid historical observations.")

        currency = metadata.get("currency") or info.get("currency")
        if not isinstance(currency, str):
            # The catalog's display currency is not proof of the returned price units.
            raise ProviderError("Yahoo Finance did not identify the price currency")
        raw_price = decimal_or_none(info.get("regularMarketPrice"))
        as_of = timestamp_or_none(info.get("regularMarketTime"))
        if raw_price is None or as_of is None:
            raw_price = decimal_or_none(metadata.get("regularMarketPrice"))
            as_of = timestamp_or_none(metadata.get("regularMarketTime"))
        if raw_price is None or as_of is None:
            # A daily timestamp identifies the provider observation, not an invented live quote.
            if accepted_timestamp is None or accepted_timestamp.tzinfo is None:
                # Yahoo should return exchange-local aware timestamps. Reject ambiguity.
                raise ProviderError("Yahoo Finance returned a price with no observation timezone")
            raw_price = history[max(history)].close
            as_of = accepted_timestamp.astimezone(UTC)
            warnings.append("Latest quote unavailable; showing the last daily historical close.")

        source_url = f"https://finance.yahoo.com/quote/{quote(ticker_name, safe='')}/"
        normalized_currency = "GBX" if currency in {"GBp", "GBX", "GBx"} else currency.upper()
        try:
            result = Snapshot(
                quote=Quote(
                    price=raw_price,
                    currency=normalized_currency,
                    as_of=as_of,
                    retrieved_at=utc_now(),
                    source="Yahoo Finance / yfinance",
                    source_url=source_url,
                    market_cap=decimal_or_none(info.get("marketCap")),
                    market_cap_currency="GBP"
                    if normalized_currency == "GBX"
                    else normalized_currency,
                    pe_ratio=float_or_none(info.get("trailingPE")),
                    # trailingAnnualDividendYield is a fraction; dividendYield may use percent.
                    dividend_yield=float_or_none(
                        info.get("trailingAnnualDividendYield"), nonnegative=True
                    ),
                    volume=None
                    if asset.asset_type == "crypto"
                    else int_or_none(info.get("regularMarketVolume")),
                    volume_unit="unavailable (provider volume units are not verified)"
                    if asset.asset_type == "crypto"
                    else "shares",
                    sector=text_or_none(info.get("sector"))
                    if asset.asset_type == "stock"
                    else None,
                    industry=text_or_none(info.get("industry"))
                    if asset.asset_type == "stock"
                    else None,
                ),
                history=[history[key] for key in sorted(history)],
                warnings=warnings,
                mode="live",
                history_basis="Yahoo Close; auto_adjust=False; no dividend reinvestment",
            )
        except ValidationError as exc:
            raise ProviderError("Yahoo Finance returned invalid quote metadata") from exc
        return result

    async def aclose(self) -> None:
        # Existing worker HTTP calls retain their own timeouts; queued calls are cancelled.
        self._executor.shutdown(wait=False, cancel_futures=True)
