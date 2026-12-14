"""Engines against actual Async PyMongo in a unique, dropped test database."""

import os
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from bson import Decimal128

from backend.app.database.store import MongoStore
from backend.app.engine.plans import build_plan, record_decision
from backend.app.engine.radar import run_radar
from backend.app.repositories.bootstrap import bootstrap
from backend.tests.engine_fixtures import seed_fx, seed_market
from backend.tests.test_engine_scenarios import buys, record_plan_purchases


@pytest.mark.mongo
@pytest.mark.skipif(
    not os.getenv("WOLF_TEST_MONGODB_URI"),
    reason="Set WOLF_TEST_MONGODB_URI to a disposable replica set",
)
async def test_real_mongo_plan_decision_ledger_and_replan() -> None:
    name = "wolf_test_" + uuid4().hex
    store = MongoStore(os.environ["WOLF_TEST_MONGODB_URI"], name)
    try:
        await store.initialize()
        await bootstrap(store)
        now = datetime.now(UTC)
        await seed_fx(store, now)
        await seed_market(store, now)
        first = await build_plan(store, trigger="initial")
        assert first["validation"]["passed"] is True
        raw = await store.db["monthly_investment_plans"].find_one({"_id": first["id"]})
        assert raw and isinstance(raw["cash_retained_gbp"], Decimal128)
        stored = await store.get("monthly_investment_plans", first["id"])
        assert stored is not None
        total = stored["purchases_gbp"] + stored["estimated_costs_gbp"]
        assert total + stored["cash_retained_gbp"] == Decimal("400.00")
        item = buys(first)[0]
        await record_decision(store, first["id"], item["id"], "approve", None, "")
        assert await store.count("transactions") == 0
        await record_plan_purchases(store, first)  # Multi-document ledger transactions.
        assert await store.count("transactions") == len(buys(first)) + 1
        preferences = await store.get("allocation_preferences", 1)
        assert preferences is not None
        preferences["monthly_budget_gbp"] = Decimal("800.00")
        await store.put("allocation_preferences", 1, preferences)
        second = await build_plan(store, trigger="budget_change")
        assert second["kind"] == "rebalance" and second["version"] == first["version"] + 1
        assert second["validation"]["passed"] is True
        assert {"ACCUMULATE", "HOLD"} & {i["action"] for i in second["items"]}
        await run_radar(store)
        assert await store.count("monthly_investment_plans") == 2  # History is preserved.
    finally:
        await store.client.drop_database(name)
        await store.close()
