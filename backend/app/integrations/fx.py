"""ECB reference exchange rates through the keyless Frankfurter API.

Source: https://frankfurter.dev (European Central Bank reference rates, published on
TARGET working days around 16:00 CET). Rates are stored as GBP per one unit of the
foreign currency, the convention used by `analytics.currency.to_gbp`. Reference rates
are not dealing rates; broker conversion spreads are modelled separately as costs.
"""

import json
import re
from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from .base import ProviderError, RateLimiter, with_retry
from .schemas import utc_now

SOURCE = "ECB reference rates via Frankfurter"
# ECB publication is ~16:00 CET; 15:00 UTC avoids marking a rate available too early.
PUBLICATION_TIME = time(15, 0, tzinfo=UTC)
CURRENCY = re.compile(r"^[A-Z]{3}$")


def rate_documents(payload: dict[str, Any], url: str) -> list[dict[str, Any]]:
    """Normalise a Frankfurter response (latest or time series) with base GBP."""
    if payload.get("base") != "GBP":
        raise ProviderError("FX provider returned an unexpected base currency")
    raw = payload.get("rates")
    if not isinstance(raw, dict):
        raise ProviderError("FX provider returned no rates")
    # Latest responses map currency → rate; time series map date → {currency → rate}.
    series = (
        raw if all(isinstance(value, dict) for value in raw.values()) else {payload["date"]: raw}
    )
    retrieved = utc_now()
    documents = []
    for day, rates in series.items():
        observed = datetime.combine(date.fromisoformat(str(day)), PUBLICATION_TIME)
        for currency, value in rates.items():
            try:
                units_per_gbp = Decimal(str(value))
            except InvalidOperation:
                continue
            if not CURRENCY.match(currency) or not units_per_gbp.is_finite() or units_per_gbp <= 0:
                continue
            documents.append(
                {
                    "currency": currency,
                    "date": observed,
                    "rate_to_gbp": Decimal(1) / units_per_gbp,
                    "units_per_gbp": units_per_gbp,
                    "source": SOURCE,
                    "source_url": url,
                    "retrieved_at": retrieved,
                }
            )
    return documents


class FXProvider:
    def __init__(self, base_url: str, *, client: httpx.AsyncClient | None = None) -> None:
        if not base_url.startswith("https://"):
            raise ValueError("FX provider must use HTTPS")
        self.base_url = base_url.rstrip("/")
        self._owns_client = client is None
        self.client = client or httpx.AsyncClient(timeout=httpx.Timeout(15, connect=5))
        self.limiter = RateLimiter(0.5)

    async def _get(self, path: str, currencies: list[str]) -> list[dict[str, Any]]:
        symbols = sorted({value for value in currencies if CURRENCY.match(value)} - {"GBP"})
        if not symbols:
            return []
        url = f"{self.base_url}/{path}?base=GBP&symbols={','.join(symbols)}"

        async def fetch() -> list[dict[str, Any]]:
            await self.limiter.wait()
            try:
                response = await self.client.get(url, follow_redirects=False)
            except httpx.RequestError as exc:
                raise ProviderError("FX provider request failed", retryable=True) from exc
            if response.is_error:
                raise ProviderError(
                    f"FX provider returned HTTP {response.status_code}",
                    retryable=response.status_code in {429, 500, 502, 503, 504},
                )
            try:
                payload = json.loads(response.content)
            except ValueError as exc:
                raise ProviderError("FX provider returned invalid JSON") from exc
            if not isinstance(payload, dict):
                raise ProviderError("FX provider returned an invalid payload")
            return rate_documents(payload, url)

        return await with_retry(fetch)

    async def latest(self, currencies: list[str]) -> list[dict[str, Any]]:
        return await self._get("latest", currencies)

    async def history(self, currencies: list[str], start: date, end: date) -> list[dict[str, Any]]:
        if end < start or (end - start).days > 3700:
            raise ValueError("FX history range must be ascending and at most ten years")
        return await self._get(f"{start.isoformat()}..{end.isoformat()}", currencies)

    async def aclose(self) -> None:
        if self._owns_client:
            await self.client.aclose()
