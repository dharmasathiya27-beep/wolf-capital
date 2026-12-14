from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from backend.app.analytics.goal_intelligence import goal_intelligence
from backend.app.engine.journal import evaluate_entry, summarise
from backend.app.repositories.bootstrap import bootstrap
from backend.app.services.market import MarketRepository
from backend.tests.engine_fixtures import FixtureMarket
from backend.tests.memory_store import MemoryStore


def series(start: date, values: list[float]) -> list[tuple[date, Decimal]]:
    return [(start + timedelta(days=i), Decimal(str(v))) for i, v in enumerate(values)]


def test_journal_horizons_never_use_unmatured_or_future_information() -> None:
    created = datetime(2026, 1, 1, tzinfo=UTC)
    entry = {"created_at": created, "price_at_analysis": Decimal(100), "action": "BUY"}
    prices = series(date(2026, 1, 1), [100 + i * 0.1 for i in range(400)])
    benchmark = series(date(2026, 1, 1), [100 + i * 0.2 for i in range(400)])
    result = evaluate_entry(entry, prices, benchmark, today=date(2026, 3, 1))
    assert result["1m"]["status"] == "evaluated"
    assert result["3m"]["status"] == "pending"  # Matures on 2 April; data exists but is unused.
    assert result["1y"]["status"] == "pending"
    assert result["1m"]["outcome"] == "underperformed"  # Failures are reported, not hidden.
    assert summarise([{"strategy": "growth", "horizons": result}])["by_strategy"]["growth"][
        "1m"
    ] == {"evaluated": 1, "favourable": 0}
    sale = evaluate_entry({**entry, "action": "EXIT"}, prices, benchmark, date(2026, 3, 1))
    assert sale["1m"]["outcome"] == "helpful"


def test_goal_intelligence_separates_contributions_from_gains_and_never_tunes_returns() -> None:
    goal = {
        "id": 1,
        "name": "First £10,000",
        "target_gbp": Decimal(10000),
        "target_date": date(2028, 12, 31),
        "current_value_gbp": Decimal(0),
        "annual_return": Decimal("0.05"),
    }
    today = date(2026, 12, 14)
    low = goal_intelligence(goal, Decimal(400), today, Decimal("1050"), Decimal("1000"))
    high = goal_intelligence(goal, Decimal(800), today, Decimal("1050"), Decimal("1000"))
    assert low["progress"]["investment_gains_gbp"] == Decimal("50.00")
    assert [s["annual_return"] for s in low["scenarios"].values()] == [0.02, 0.05, 0.08]
    assert [s["annual_return"] for s in high["scenarios"].values()] == [0.02, 0.05, 0.08]
    base_low, base_high = low["scenarios"]["base"], high["scenarios"]["base"]
    assert base_high["projected_value_gbp"] > base_low["projected_value_gbp"]
    assert base_low["required_monthly_gbp"] == base_high["required_monthly_gbp"]
    assert (
        base_low["projected_value_gbp"]
        == Decimal("1050.00")
        + base_low["of_which_contributions_gbp"]
        + base_low["of_which_growth_gbp"]
    )
    grown = base_low["with_contribution_growth"]
    assert grown["of_which_contributions_gbp"] > base_low["of_which_contributions_gbp"]
    assert low["inflation"]["target_in_future_pounds_gbp"] > Decimal(10000)


async def test_provider_sector_fills_gaps_without_overwriting_owner_values() -> None:
    store = MemoryStore()
    await bootstrap(store)
    now = datetime.now(UTC)

    class Classified(FixtureMarket):
        async def snapshot(self, asset, period):  # type: ignore[no-untyped-def]
            result = await super().snapshot(asset, period)
            quote = result.quote.model_copy(update={"sector": "Technology", "industry": "Chips"})
            return result.model_copy(update={"quote": quote})

    from backend.app.integrations import AssetDefinition

    repository = MarketRepository(Classified(now), ttl_seconds=1)  # type: ignore[arg-type]
    msft = await store.get("assets", "msft")
    assert msft is not None
    await repository.snapshot(store, AssetDefinition.model_validate(msft), "1y", "live")
    updated = await store.get("assets", "msft")
    assert updated is not None and updated["sector"] == "Technology"
    assert updated["classification_source"].startswith("TEST FIXTURE")
    googl = await store.get("assets", "googl")
    assert googl is not None
    googl["sector"] = "Owner classification"
    await store.put("assets", "googl", googl)
    await repository.snapshot(store, AssetDefinition.model_validate(googl), "1y", "live")
    kept = await store.get("assets", "googl")
    assert kept is not None and kept["sector"] == "Owner classification"
