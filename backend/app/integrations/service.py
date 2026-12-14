"""Explicit source selection, bounded cache, deduplication, and freshness labels."""

import asyncio
import math
import time
from collections import OrderedDict
from datetime import timedelta

from .base import MarketDataProvider, ProviderError
from .catalog import AssetDefinition
from .coingecko import CoinGeckoProvider
from .fixtures import FixtureProvider
from .schemas import PERIOD_DAYS, DataMode, Period, Snapshot, utc_now
from .yahoo import YahooProvider


class MarketDataService:
    def __init__(
        self,
        *,
        mode: DataMode = "live",
        coingecko_api_key: str | None = None,
        cache_ttl: float = 120,
        snapshot_timeout: float = 50,
        yahoo: MarketDataProvider | None = None,
        coingecko: MarketDataProvider | None = None,
    ) -> None:
        if mode not in {"live", "fixture"}:
            raise ValueError("market data mode must be live or fixture")
        if not math.isfinite(snapshot_timeout) or snapshot_timeout <= 0:
            raise ValueError("snapshot timeout must be finite and positive")
        if not math.isfinite(cache_ttl) or cache_ttl < 0:
            raise ValueError("cache TTL must be finite and nonnegative")
        self.mode = mode
        self.cache_ttl = cache_ttl
        self.snapshot_timeout = snapshot_timeout
        self._yahoo = yahoo or YahooProvider()
        self._coingecko = coingecko or CoinGeckoProvider(api_key=coingecko_api_key)
        self._fixture = FixtureProvider()
        self._cache: OrderedDict[tuple[str, Period], tuple[float, Snapshot]] = OrderedDict()
        self._inflight: dict[tuple[str, Period], asyncio.Task[Snapshot]] = {}

    async def snapshot(self, asset: AssetDefinition, period: Period = "1y") -> Snapshot:
        if period not in PERIOD_DAYS:
            raise ValueError("unsupported history period")
        key = (asset.id, period)
        cached = self._cache.get(key)
        if cached and time.monotonic() - cached[0] < self.cache_ttl:
            self._cache.move_to_end(key)
            return cached[1].model_copy(deep=True)
        task = self._inflight.get(key)
        if task is None:
            task = asyncio.create_task(self._fetch_with_timeout(asset, period))
            self._inflight[key] = task

            def remove_inflight(completed: asyncio.Task[Snapshot]) -> None:
                self._inflight.pop(key, None)
                # Retrieve exceptions even if every waiting HTTP request was cancelled.
                if not completed.cancelled():
                    completed.exception()

            task.add_done_callback(remove_inflight)
        result = await asyncio.shield(task)
        self._cache[key] = (time.monotonic(), result)
        self._cache.move_to_end(key)
        while len(self._cache) > 256:
            self._cache.popitem(last=False)
        return result.model_copy(deep=True)

    async def _fetch_with_timeout(self, asset: AssetDefinition, period: Period) -> Snapshot:
        try:
            # One budget covers request queues, rate limits, retries, and live-source fallback.
            async with asyncio.timeout(self.snapshot_timeout):
                return await self._fetch(asset, period)
        except TimeoutError as exc:
            raise ProviderError("Market data retrieval timed out") from exc

    async def _fetch(self, asset: AssetDefinition, period: Period) -> Snapshot:
        if self.mode == "fixture":
            return await self._fixture.snapshot(asset, period)
        if asset.asset_type == "crypto":
            try:
                result = await self._coingecko.snapshot(asset, period)
            except ProviderError:
                # A documented second live source, never an invented price.
                result = await self._yahoo.snapshot(asset, period)
                result.warnings.append(
                    "CoinGecko unavailable; retrieved live-source data from Yahoo Finance."
                )
        else:
            result = await self._yahoo.snapshot(asset, period)
        if result.mode != "live":
            raise ProviderError("Live provider returned a non-live snapshot")
        age = utc_now() - result.quote.as_of
        stale_after = timedelta(hours=1) if asset.asset_type == "crypto" else timedelta(days=4)
        if age > stale_after:
            result.warnings.append(
                "The latest provider observation is stale; check its source timestamp."
            )
        if age < -timedelta(minutes=5):
            raise ProviderError("Provider returned a quote timestamp in the future")
        return result

    async def aclose(self) -> None:
        tasks = list(self._inflight.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await self._yahoo.aclose()
        await self._coingecko.aclose()
