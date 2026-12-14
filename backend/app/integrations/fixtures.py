"""Synthetic development examples. They are never a live-provider fallback."""

import math
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from .catalog import AssetDefinition
from .schemas import PERIOD_DAYS, Period, PriceBar, Quote, Snapshot, utc_now


class FixtureProvider:
    async def snapshot(self, asset: AssetDefinition, period: Period) -> Snapshot:
        # An intentionally fixed date stops synthetic history pretending to be a live feed.
        anchor = datetime(2025, 1, 1, 16, 0, tzinfo=UTC)
        seed = sum(ord(char) for char in asset.id)
        base = Decimal(20 + seed % 300)
        history = []
        for offset in range(PERIOD_DAYS[period] + 1):
            day = anchor - timedelta(days=PERIOD_DAYS[period] - offset)
            if asset.asset_type != "crypto" and day.weekday() >= 5:
                continue
            change = Decimal(str(1 + offset * 0.0006 + math.sin(offset / 9 + seed) * 0.025))
            price = (base * change).quantize(Decimal("0.0001"))
            history.append(
                PriceBar(date=day.date(), open=price, high=price, low=price, close=price)
            )
        return Snapshot(
            quote=Quote(
                price=history[-1].close,
                currency=asset.currency,
                as_of=anchor,
                retrieved_at=utc_now(),
                source="Synthetic development fixture",
                source_url="fixture://synthetic-development-only",
                volume_unit="unavailable",
            ),
            history=history,
            warnings=[
                "SYNTHETIC DEVELOPMENT DATA: invented examples, "
                "not historical or current market prices.",
                "Financial metrics are unavailable in fixture mode.",
            ],
            mode="fixture",
            history_basis="Synthetic examples; no investment evidence",
        )

    async def aclose(self) -> None:
        return None
