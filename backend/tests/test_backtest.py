from datetime import UTC, date, datetime, timedelta

from backend.app.engine.backtest import run_backtest
from backend.app.integrations import ASSETS_BY_ID
from backend.app.repositories.bootstrap import bootstrap
from backend.app.services.workflows import run_workflow
from backend.tests.engine_fixtures import LIVE_TEST_CONFIG, FixtureMarket, seed_fx, seed_market
from backend.tests.memory_store import MemoryStore


async def test_walk_forward_decisions_never_see_future_prices() -> None:
    now = datetime.now(UTC)
    market = FixtureMarket(now)
    universe = [
        (ASSETS_BY_ID[key], await market.snapshot(ASSETS_BY_ID[key], "1y"))
        for key in ("bitcoin", "ethereum")
    ]
    last = universe[0][1].history[-1].date
    dates = [last - timedelta(days=30 * k) for k in range(8, -1, -1)]
    baseline = run_backtest("crypto", universe, universe[0][1], dates)
    assert baseline["testable"] is True and baseline["periods"] == 8
    assert baseline["metrics"]["max_drawdown"] is not None
    assert 0 <= baseline["cash_periods"] <= 8
    # Crash every price after the fourth rebalance date: earlier decisions must not change.
    cutoff: date = dates[4]
    shocked = []
    for asset, snapshot in universe:
        bars = [
            bar if bar.date <= cutoff else bar.model_copy(update={"close": bar.close / 10})
            for bar in snapshot.history
        ]
        shocked.append((asset, snapshot.model_copy(update={"history": bars})))
    after = run_backtest("crypto", shocked, shocked[0][1], dates)
    assert after["decisions"][:5] == baseline["decisions"][:5]
    assert after["metrics"]["total_return"] < baseline["metrics"]["total_return"]


async def test_fundamental_strategies_are_flagged_untestable_and_results_are_stored() -> None:
    store = MemoryStore()
    await bootstrap(store)
    await seed_fx(store, datetime.now(UTC))
    await seed_market(store, datetime.now(UTC))
    result = await run_workflow("backtest", {"strategy": "growth"}, store, LIVE_TEST_CONFIG)
    assert result["testable"] is False
    assert "not meaningful" in result["limitations"][0]
    stored = await run_workflow("backtest", {"strategy": "crypto"}, store, LIVE_TEST_CONFIG)
    assert stored["testable"] is True
    assert await store.count("strategy_evaluations") == 2
