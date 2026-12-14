"""Clearly labelled TEST FIXTURES for engine scenarios. Never used by the application.

A mocked market provider supplies deterministic snapshots that pass through the real
MarketRepository, screening workflow and engines. Values are invented for testing and
are not observations of the named securities.
"""

import math
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from pydantic import SecretStr

from backend.app.core.config import Settings
from backend.app.database.keys import snapshot_key
from backend.app.database.store import Store
from backend.app.integrations import AssetDefinition
from backend.app.integrations.schemas import Period, PriceBar, Quote, Snapshot
from backend.app.services.market import MarketRepository
from backend.app.services.workflows import run_workflow

FIXTURE_SOURCE = "TEST FIXTURE provider (mocked, not market data)"
LIVE_TEST_CONFIG = Settings(
    _env_file=None,  # type: ignore[call-arg]
    environment="test",
    api_token=SecretStr("x" * 32),
    market_data_mode="live",
    job_backend="inline",
)

# asset_id → (daily drift, wiggle amplitude, sector, market cap in quote currency, P/E)
PRICE_PROFILES: dict[str, tuple[float, float, str | None, int, float | None]] = {
    "vwrl-l": (0.0004, 0.004, None, 0, None),
    "vusa-l": (0.0005, 0.005, None, 0, None),
    "msft": (0.0008, 0.006, "Technology", 3_000_000_000_000, 32.0),
    "googl": (0.0007, 0.007, "Communication Services", 2_000_000_000_000, 22.0),
    "amzn": (0.0006, 0.008, "Consumer Discretionary", 1_900_000_000_000, 35.0),
    "meta": (0.0007, 0.008, "Communication Services", 1_400_000_000_000, 24.0),
    "xlon-rr": (0.0010, 0.008, "Industrials", 4_000_000_000_000, 18.0),  # GBX market cap
    "avgo": (0.0012, 0.010, "Healthcare", 1_200_000_000, None),
    "bitcoin": (0.0010, 0.020, None, 1_500_000_000_000, None),
    "ethereum": (0.0008, 0.025, None, 400_000_000_000, None),
}

# Invented annual statement summaries with provenance, shaped like the SEC adapter output.
FUNDAMENTALS: dict[str, dict[str, Any]] = {
    "msft": {
        "revenue_growth": 0.15,
        "operating_margin": 0.44,
        "free_cash_flow": "70000000000",
        "earnings_growth": 0.2,
        "interest_coverage": 40.0,
        "cash_runway_months": 600.0,
        "debt_to_equity": 0.3,
    },
    "googl": {
        "revenue_growth": 0.13,
        "operating_margin": 0.30,
        "free_cash_flow": "60000000000",
        "earnings_growth": 0.25,
        "interest_coverage": 100.0,
        "cash_runway_months": 600.0,
        "debt_to_equity": 0.1,
    },
    "amzn": {
        "revenue_growth": 0.11,
        "operating_margin": 0.10,
        "free_cash_flow": "30000000000",
        "earnings_growth": 0.5,
        "interest_coverage": 10.0,
        "cash_runway_months": 600.0,
        "debt_to_equity": 0.5,
    },
    "meta": {
        "revenue_growth": 0.2,
        "operating_margin": 0.38,
        "free_cash_flow": "40000000000",
        "earnings_growth": 0.3,
        "interest_coverage": 50.0,
        "cash_runway_months": 600.0,
        "debt_to_equity": 0.2,
    },
    "xlon-rr": {
        "revenue_growth": 0.08,
        "operating_margin": 0.15,
        "operating_margin_change": 0.05,
        "fcf_growth": 0.6,
        "debt_growth": -0.2,
        "free_cash_flow": "2000000000",
        "currency": "GBP",
        "interest_coverage": 6.0,
        "cash_runway_months": 600.0,
    },
    "avgo": {
        "revenue_growth": 0.6,
        "cash_runway_months": 36.0,
        "share_dilution": 0.05,
        "free_cash_flow": "-20000000",
        "operating_margin": -0.3,
        "interest_coverage": 3.0,
    },
}


class FixtureMarket:
    """Deterministic mocked provider presenting itself as live mode for engine tests."""

    def __init__(self, now: datetime, age: timedelta = timedelta(hours=2)) -> None:
        self.now = now
        self.age = age

    async def snapshot(self, asset: AssetDefinition, period: Period) -> Snapshot:
        drift, amplitude, _, cap, pe = PRICE_PROFILES[asset.id]
        observed = self.now - self.age
        bars = []
        days = 365 if asset.asset_type == "crypto" else 260
        for index in range(days):
            day = (observed - timedelta(days=days - 1 - index)).date()
            value = 100 * (1 + drift) ** index * (1 + amplitude * math.sin(index / 3))
            close = Decimal(str(round(value, 4)))
            bars.append(
                PriceBar(
                    date=day,
                    close=close,
                    high=close,
                    low=close,
                    open=close,
                    volume=None if asset.asset_type == "crypto" else 5_000_000,
                )
            )
        return Snapshot(
            quote=Quote(
                price=bars[-1].close,
                currency=asset.currency,
                as_of=observed,
                retrieved_at=observed,
                source=FIXTURE_SOURCE,
                source_url="https://example.invalid/test-fixture",
                market_cap=Decimal(cap) if cap else None,
                market_cap_currency=asset.currency if cap else None,
                pe_ratio=pe,
            ),
            history=bars,
            mode="live",
            history_basis="TEST FIXTURE",
        )

    async def aclose(self) -> None:
        pass


async def seed_fx(store: Store, now: datetime) -> None:
    for currency, rate in (("USD", "0.78"), ("EUR", "0.84"), ("INR", "0.0094")):
        await store.put(
            "fx_rates",
            f"test:{currency}",
            {
                "currency": currency,
                "date": now - timedelta(days=1),
                "rate_to_gbp": Decimal(rate),
                "source": "TEST FIXTURE FX",
            },
        )


async def seed_market(
    store: Store,
    now: datetime,
    asset_ids: list[str] | None = None,
    age: timedelta = timedelta(hours=2),
    fundamentals: dict[str, dict[str, Any]] | None = None,
) -> None:
    """Prices, sectors and fundamentals for the fixture universe, then a live screen."""
    repository = MarketRepository(FixtureMarket(now, age), ttl_seconds=1)  # type: ignore[arg-type]
    ids = asset_ids or list(PRICE_PROFILES)
    facts = FUNDAMENTALS | (fundamentals or {})
    for asset_id in ids:
        record = await store.get("assets", asset_id)
        assert record is not None
        sector = PRICE_PROFILES[asset_id][2]
        if sector:
            record["sector"] = sector
            await store.put("assets", asset_id, record)
        await store.delete("market_snapshots", snapshot_key(asset_id, "1y", "live"))
        await repository.snapshot(store, AssetDefinition.model_validate(record), "1y", "live")
        if asset_id in facts:
            await store.put(
                "financial_statements",
                f"{asset_id}:test",
                {
                    "asset_id": asset_id,
                    "source": "TEST FIXTURE financials",
                    "available_at": (now - timedelta(days=60)).date().isoformat(),
                    "reporting_period": (now - timedelta(days=90)).date().isoformat(),
                    "currency": "USD",
                    **facts[asset_id],
                },
            )
    await run_workflow("screening", {"asset_ids": ids}, store, LIVE_TEST_CONFIG)
