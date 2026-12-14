import asyncio
import copy
from datetime import UTC, datetime
from decimal import Decimal, Inexact
from typing import Any

import pytest

from scripts.migrate_postgres_to_mongo import digest, document_for, migrate


class MemoryStore:
    def __init__(self) -> None:
        self.documents: dict[tuple[str, str | int], dict[str, Any]] = {}
        self.leases: dict[str, str] = {}

    async def get(self, collection: str, key: str | int) -> dict[str, Any] | None:
        return copy.deepcopy(self.documents.get((collection, key)))

    async def put(
        self, collection: str, key: str | int, document: dict[str, Any], *, if_absent: bool = False
    ) -> bool:
        present = (collection, key) in self.documents
        if not present or not if_absent:
            self.documents[collection, key] = copy.deepcopy({**document, "id": key})
        return not present

    async def acquire_lease(self, key: str, owner: str, seconds: int) -> bool:
        if key in self.leases and self.leases[key] != owner:
            return False
        self.leases[key] = owner
        return True

    async def release_lease(self, key: str, owner: str) -> None:
        if self.leases.get(key) == owner:
            del self.leases[key]


def source_rows() -> dict[str, list[dict[str, Any]]]:
    return {
        "assets": [{"id": "msft", "ticker": "MSFT", "exchange": "NASDAQ"}],
        "app_settings": [{"id": 1, "monthly_budget_gbp": Decimal("400.37")}],
        "financial_goals": [{"id": 9, "target_gbp": Decimal("10000.01")}],
        "watchlist": [{"asset_id": "msft", "created_at": datetime(2026, 12, 14, tzinfo=UTC)}],
        "market_snapshots": [
            {
                "id": 4,
                "asset_id": "msft",
                "period": "1mo",
                "mode": "live",
                "payload": {"price": "123.4567890123"},
            }
        ],
        "historical_prices": [
            {
                "id": 5,
                "asset_id": "msft",
                "date": "2026-12-14",
                "source": "Yahoo",
                "mode": "live",
                "close": Decimal("123.4567890123"),
                "volume": None,
            }
        ],
    }


def test_dry_run_does_not_write_and_exact_values_survive_idempotent_import() -> None:
    async def check() -> None:
        store = MemoryStore()
        rows = source_rows()
        report = await migrate(rows)
        assert report["mode"] == "dry-run"
        assert not store.documents
        applied = await migrate(rows, store, apply=True)  # type: ignore[arg-type]
        assert applied["verified"] is True
        size = len(store.documents)
        assert await migrate(rows, store, apply=True) == applied  # type: ignore[arg-type]
        assert len(store.documents) == size
        budget = await store.get("allocation_preferences", 1)
        assert budget is not None and budget["monthly_budget_gbp"] == Decimal("400.37")
        watchlist = await store.get("watchlists", "msft")
        assert watchlist is not None and watchlist["asset_id"] == "msft"

    asyncio.run(check())


def test_conflict_is_detected_before_any_records_are_written() -> None:
    async def check() -> None:
        store = MemoryStore()
        await store.put("financial_goals", 9, {"target_gbp": Decimal("999")})
        with pytest.raises(ValueError, match="Destination conflict"):
            await migrate(source_rows(), store, apply=True)  # type: ignore[arg-type]
        assert len(store.documents) == 1

    asyncio.run(check())


def test_orphan_reference_and_inexact_decimal_are_rejected() -> None:
    rows = source_rows()
    rows["watchlist"][0]["asset_id"] = "missing"
    with pytest.raises(ValueError, match="Orphaned"):
        asyncio.run(migrate(rows))
    with pytest.raises(Inexact):
        document_for(
            "app_settings",
            {"id": 1, "monthly_budget_gbp": Decimal("1.23456789012345678901234567890123456789")},
        )


def test_checksum_does_not_round_34_digit_decimals_or_confuse_missing_with_zero() -> None:
    left = Decimal("1234567890123456789012345678901234")
    right = Decimal("1234567890123456789012345678901235")
    assert digest({"money": left}) != digest({"money": right})
    assert digest({"money": Decimal("1.00")}) == digest({"money": Decimal("1")})
    assert digest({"money": None}) != digest({"money": Decimal("0")})
