"""Actual Async PyMongo storage and financial transactions in a unique test database."""

import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from bson import Decimal128
from pymongo.errors import DuplicateKeyError

from backend.app.database.store import MongoStore
from backend.app.repositories.bootstrap import bootstrap
from backend.app.schemas.portfolio import TransactionCreate
from backend.app.services.portfolio import portfolio_summary, record_transaction


@pytest.mark.mongo
@pytest.mark.skipif(
    not os.getenv("WOLF_TEST_MONGODB_URI"),
    reason="Set WOLF_TEST_MONGODB_URI to a disposable replica set",
)
async def test_real_mongo_exact_money_indexes_rollback_and_restart() -> None:
    name = "wolf_test_" + uuid4().hex
    uri = os.environ["WOLF_TEST_MONGODB_URI"]
    store = MongoStore(uri, name)
    try:
        await store.initialize()
        await bootstrap(store)
        settings = await store.get("allocation_preferences", 1)
        assert settings is not None
        settings["monthly_budget_gbp"] = Decimal("400.37")
        await store.put("allocation_preferences", 1, settings)
        raw = await store.db["allocation_preferences"].find_one({"_id": 1})
        assert raw and isinstance(raw["monthly_budget_gbp"], Decimal128)
        assert raw["monthly_budget_gbp"].to_decimal() == Decimal("400.37")
        assert not await store.put(
            "allocation_preferences", 1, {"monthly_budget_gbp": Decimal(999)}, if_absent=True
        )
        with pytest.raises(DuplicateKeyError):
            await store.put("assets", "duplicate", {"ticker": "MSFT", "exchange": "NASDAQ"})
        at = datetime.now(UTC) - timedelta(days=1)
        deposit = TransactionCreate(
            kind="deposit", amount=Decimal("1000.37"), occurred_at=at, idempotency_key="deposit"
        )
        await record_transaction(store, "personal", deposit)
        buy = TransactionCreate(
            kind="buy",
            asset_id="msft",
            quantity=Decimal(2),
            price=Decimal(100),
            currency="USD",
            fx_to_gbp=Decimal("0.79"),
            fee_gbp=Decimal(1),
            occurred_at=at + timedelta(minutes=1),
            idempotency_key="buy",
        )
        await record_transaction(store, "personal", buy)
        await record_transaction(store, "personal", buy)
        assert await store.count("transactions") == 2
        invalid = buy.model_copy(
            update={"kind": "sell", "quantity": Decimal(3), "idempotency_key": "invalid"}
        )
        with pytest.raises(ValueError):
            await record_transaction(store, "personal", invalid)
        assert await store.count("transactions") == 2
        summary = await portfolio_summary(store, "personal")
        assert summary["cash_gbp"] == Decimal("841.37")
        assert summary["cost_basis_gbp"] == Decimal("159.00")
        await store.close()
        store = MongoStore(uri, name)
        await store.initialize()
        retained = await store.get("allocation_preferences", 1)
        assert retained and retained["monthly_budget_gbp"] == Decimal("400.37")
        assert await store.count("transactions") == 2
        assert await store.acquire_lease("same", "a", 10)
        assert not await store.acquire_lease("same", "b", 10)
        await store.release_lease("same", "a")
        assert await store.acquire_lease("same", "b", 10)
    finally:
        await store.client.drop_database(name)
        await store.close()
