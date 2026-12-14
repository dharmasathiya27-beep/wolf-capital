"""CoinGecko's documented Public/Demo API; secrets travel in headers only.

Sources: https://docs.coingecko.com/reference/coins-markets and
https://docs.coingecko.com/reference/coins-id-market-chart .
market_chart prices are samples, not OHLC candles or exchange volume.
"""

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import httpx
from pydantic import ValidationError

from .base import ProviderError, RateLimiter, with_retry
from .catalog import AssetDefinition
from .schemas import PERIOD_DAYS, Period, PriceBar, Quote, Snapshot, utc_now
from .yahoo import decimal_or_none, timestamp_or_none


class CoinGeckoProvider:
    def __init__(
        self, *, api_key: str | None = None, client: httpx.AsyncClient | None = None
    ) -> None:
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            base_url="https://api.coingecko.com/api/v3/",
            timeout=httpx.Timeout(10, connect=5),
            limits=httpx.Limits(max_connections=4, max_keepalive_connections=2),
        )
        self._headers = {"x-cg-demo-api-key": api_key} if api_key else {}
        self._limiter = RateLimiter(3.0)

    async def _get(self, path: str, params: dict[str, str | int]) -> Any:
        async def fetch() -> Any:
            await self._limiter.wait()
            try:
                response = await self._client.get(path, params=params, headers=self._headers)
            except httpx.RequestError as exc:
                raise ProviderError("CoinGecko request failed", retryable=True) from exc
            if response.is_error:
                retry_after = 0.0
                try:
                    retry_after = float(response.headers.get("retry-after", "0"))
                except ValueError:
                    pass
                raise ProviderError(
                    f"CoinGecko returned HTTP {response.status_code}",
                    retryable=response.status_code in {408, 429, 500, 502, 503, 504},
                    retry_after=retry_after,
                )
            try:
                return json.loads(response.content, parse_float=Decimal)
            except (ValueError, UnicodeDecodeError) as exc:
                raise ProviderError("CoinGecko returned invalid JSON") from exc

        return await with_retry(fetch)

    async def snapshot(self, asset: AssetDefinition, period: Period) -> Snapshot:
        if asset.asset_type != "crypto" or asset.id not in {"bitcoin", "ethereum"}:
            raise ProviderError("Asset is not supported by the configured CoinGecko adapter")
        markets = await self._get("coins/markets", {"vs_currency": "gbp", "ids": asset.id})
        if not isinstance(markets, list) or not markets or not isinstance(markets[0], dict):
            raise ProviderError("CoinGecko returned no quote")
        market = markets[0]
        if market.get("id") != asset.id:
            raise ProviderError("CoinGecko quote did not match the requested asset")
        try:
            as_of = datetime.fromisoformat(str(market["last_updated"]).replace("Z", "+00:00"))
            if as_of.tzinfo is None:
                raise ValueError("missing timezone")
        except (KeyError, ValueError) as exc:
            raise ProviderError("CoinGecko did not return a valid quote timestamp") from exc
        price = decimal_or_none(market.get("current_price"))
        if price is None:
            raise ProviderError("CoinGecko did not return a valid price")
        chart = await self._get(
            f"coins/{asset.id}/market_chart",
            {"vs_currency": "gbp", "days": PERIOD_DAYS[period], "interval": "daily"},
        )
        if not isinstance(chart, dict) or not isinstance(chart.get("prices"), list):
            raise ProviderError("CoinGecko returned invalid historical prices")
        history: dict[date, PriceBar] = {}
        latest_timestamps: dict[date, datetime] = {}
        rejected = 0
        for point in chart["prices"]:
            if not isinstance(point, list) or len(point) != 2:
                rejected += 1
                continue
            raw_timestamp = decimal_or_none(point[0])
            timestamp = (
                timestamp_or_none(raw_timestamp / 1000) if raw_timestamp is not None else None
            )
            close = decimal_or_none(point[1])
            if timestamp is None or close is None:
                rejected += 1
                continue
            day = timestamp.date()
            if day not in latest_timestamps or timestamp > latest_timestamps[day]:
                history[day] = PriceBar(date=day, close=close)
                latest_timestamps[day] = timestamp
        if not history:
            raise ProviderError("CoinGecko returned no valid historical prices")
        warnings = [
            "Crypto prices are exchange-aggregated observations, not executable quotes.",
            "Historical values are daily UTC price samples; OHLC and traded units are unavailable.",
        ]
        if rejected:
            warnings.append(f"Rejected {rejected} invalid historical observations.")
        try:
            return Snapshot(
                quote=Quote(
                    price=price,
                    currency="GBP",
                    as_of=as_of.astimezone(UTC),
                    retrieved_at=utc_now(),
                    source="CoinGecko",
                    source_url=f"https://www.coingecko.com/en/coins/{asset.id}",
                    market_cap=decimal_or_none(market.get("market_cap")),
                    market_cap_currency="GBP",
                    volume_unit="unavailable (provider reports 24-hour monetary turnover)",
                ),
                history=[history[key] for key in sorted(history)],
                warnings=warnings,
                mode="live",
                history_basis="CoinGecko daily UTC price samples, not OHLC candles",
            )
        except ValidationError as exc:
            raise ProviderError("CoinGecko returned invalid quote metadata") from exc

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()
