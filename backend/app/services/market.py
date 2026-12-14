from datetime import UTC, datetime, timedelta
from decimal import Decimal

from backend.app.database.keys import history_key, snapshot_key
from backend.app.database.store import Store
from backend.app.integrations import AssetDefinition, MarketDataService, ProviderError, Snapshot
from backend.app.integrations.schemas import Period, PriceBar


class MarketRepository:
    def __init__(self, provider: MarketDataService, ttl_seconds: int = 900) -> None:
        self.provider = provider
        self.ttl_seconds = ttl_seconds

    async def snapshot(
        self, store: Store, asset: AssetDefinition, period: Period, mode: str
    ) -> tuple[Snapshot, bool]:
        key = snapshot_key(asset.id, period, mode)
        cached = await store.get("market_snapshots", key)
        now = datetime.now(UTC)
        if cached and now - cached["retrieved_at"] < timedelta(seconds=self.ttl_seconds):
            result = Snapshot.model_validate(cached["payload"])
            return result, self._observation_stale(result, asset)
        try:
            result = await self.provider.snapshot(asset, period)
        except ProviderError:
            if not cached:
                raise
            result = Snapshot.model_validate(cached["payload"])
            result.warnings.append(
                "Provider unavailable. Showing stored observations marked stale."
            )
            return result, True
        await store.put(
            "market_snapshots",
            key,
            {
                "asset_id": asset.id,
                "period": period,
                "mode": mode,
                "payload": result.model_dump(mode="json"),
                "retrieved_at": result.quote.retrieved_at,
            },
        )
        for bar in result.history:
            await store.put(
                "historical_prices",
                history_key(asset.id, bar.date, result.quote.source, mode),
                {
                    "asset_id": asset.id,
                    **bar.model_dump(),
                    "currency": result.quote.currency,
                    "source": result.quote.source,
                    "mode": mode,
                    "retrieved_at": result.quote.retrieved_at,
                },
            )
        current = await store.get("assets", asset.id)
        if current and mode == "live":
            current.update(
                last_successful_update=result.quote.retrieved_at,
                data_completeness=sum(
                    value is not None
                    for value in (
                        result.quote.price,
                        result.quote.market_cap,
                        result.quote.pe_ratio,
                        result.quote.dividend_yield,
                        result.quote.volume,
                    )
                )
                / 5,
                market_cap=result.quote.market_cap,
                market_cap_currency=result.quote.market_cap_currency,
            )
            # Classification from the provider fills gaps only; owner-entered values win.
            if result.quote.sector and not current.get("sector"):
                current.update(
                    sector=result.quote.sector,
                    industry=result.quote.industry,
                    classification_source=result.quote.source,
                )
            await store.put("assets", asset.id, current)
        await store.put(
            "market_data_metadata",
            result.quote.source,
            {
                "source": result.quote.source,
                "last_successful_update": result.quote.retrieved_at,
                "validation_status": "validated",
                "mode": mode,
                "missing_fields": [
                    name for name, value in result.quote.model_dump().items() if value is None
                ],
                "conflicting_values": [],
            },
        )
        return result, self._observation_stale(result, asset)

    @staticmethod
    def _observation_stale(snapshot: Snapshot, asset: AssetDefinition) -> bool:
        threshold = timedelta(hours=1) if asset.asset_type == "crypto" else timedelta(days=4)
        return snapshot.mode == "fixture" or datetime.now(UTC) - snapshot.quote.as_of > threshold


async def latest_snapshot(store: Store, asset_id: str, mode: str = "live") -> Snapshot | None:
    records = await store.find(
        "market_snapshots",
        {"asset_id": asset_id, "mode": mode},
        sort=[("retrieved_at", -1)],
        limit=1,
    )
    if not records:
        return None
    result = Snapshot.model_validate(records[0]["payload"])
    observations = await store.find(
        "historical_prices",
        {
            "asset_id": asset_id,
            "source": result.quote.source,
            "mode": mode,
        },
        sort=[("date", -1)],
        limit=2000,
    )
    if observations:
        bars = [
            PriceBar.model_validate(
                {
                    key: value
                    for key, value in row.items()
                    if key in {"date", "open", "high", "low", "close", "volume"}
                }
            )
            for row in observations
        ]
        result = result.model_copy(update={"history": sorted(bars, key=lambda bar: bar.date)})
    return result


async def fx_at(store: Store, currency: str, at: datetime) -> Decimal | None:
    if currency == "GBP":
        return Decimal(1)
    if currency in {"GBX", "GBp"}:
        return Decimal("0.01")
    records = await store.find(
        "fx_rates", {"currency": currency, "date": {"$lte": at}}, sort=[("date", -1)], limit=1
    )
    if records and at - records[0]["date"] <= timedelta(days=7):
        return Decimal(records[0]["rate_to_gbp"])
    return None
