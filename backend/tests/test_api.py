import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from backend.app.database.keys import snapshot_key
from backend.app.integrations import ProviderError
from backend.app.integrations.catalog import ASSETS_BY_ID, CATALOG


def test_auth_health_and_docs(client: TestClient) -> None:
    assert client.get("/health").json()["database"] == "connected"
    assert client.get("/docs").status_code == 200
    assert (
        client.get("/api/dashboard", headers={"Authorization": "Bearer wrong"}).status_code == 401
    )
    client.headers.pop("Authorization")
    assert client.get("/api/settings").status_code == 401


def test_non_ascii_invalid_bearer_token_is_rejected(client: TestClient) -> None:
    response = client.get("/api/settings", headers={b"Authorization": b"Bearer \xff"})
    assert response.status_code == 401


def test_search_supported_universe(client: TestClient) -> None:
    assert client.get("/api/assets?q=microsoft").json()[0]["ticker"] == "MSFT"
    assert client.get("/api/assets?q=nvda").json()[0]["name"] == "Nvidia"
    assert client.get("/api/assets?q=alphabet").json()[0]["ticker"] == "GOOGL"
    assert client.get("/api/assets?q=bitcoin").json()[0]["id"] == "bitcoin"
    assert client.get("/api/assets?q=ethereum").json()[0]["id"] == "ethereum"
    assert client.get("/api/assets?q=%").json() == []
    assert client.get("/api/assets?q=unsupported").json() == []
    assert len(client.get("/api/assets").json()) == len(CATALOG)


def test_watchlist_idempotent_mutations(client: TestClient) -> None:
    assert client.get("/api/watchlist").json() == []
    for _ in range(2):
        assert client.post("/api/watchlist", json={"asset_id": "msft"}).status_code == 200
    assert len(client.get("/api/watchlist").json()) == 1
    assert client.get("/api/dashboard").json()["watchlist_count"] == 1
    assert client.post("/api/watchlist", json={"asset_id": "invalid"}).status_code == 404
    assert client.delete("/api/watchlist/msft").status_code == 204
    assert client.delete("/api/watchlist/msft").status_code == 204
    assert client.get("/api/watchlist").json() == []


def test_budget_settings_and_allocation_validation(client: TestClient) -> None:
    assert Decimal(client.get("/api/settings").json()["monthly_budget_gbp"]) == 400
    old_projection = client.get("/api/goals").json()[1]["projected_value_gbp"]
    response = client.patch("/api/settings", json={"monthly_budget_gbp": "650.37"})
    assert response.status_code == 200
    assert response.json()["monthly_budget_gbp"] == "650.37"
    assert Decimal(client.get("/api/goals").json()[1]["projected_value_gbp"]) > Decimal(
        old_projection
    )
    for invalid in ("-1", "1.111", "NaN", None):
        assert (
            client.patch("/api/settings", json={"monthly_budget_gbp": invalid}).status_code == 422
        )
    allocation = client.get("/api/settings").json()["allocation"]
    allocation["cash"] = 10
    assert client.patch("/api/settings", json={"allocation": allocation}).status_code == 422
    allocation["wealth_builder"] = 45
    assert client.patch("/api/settings", json={"allocation": allocation}).status_code == 200
    assert client.patch("/api/settings", json={"unknown_setting": 1}).status_code == 422


def test_goal_crud_and_validation(client: TestClient) -> None:
    goals = client.get("/api/goals").json()
    assert [goal["target_date"] for goal in goals] == ["2028-12-31", "2031-12-31"]
    assert all(goal["assumptions"] and goal["annual_return"] == 0.05 for goal in goals)
    payload = {
        "name": "Holiday scenario",
        "target_gbp": "5000.00",
        "target_date": "2029-12-31",
        "current_value_gbp": "123.45",
        "annual_return": 0,
    }
    response = client.post("/api/goals", json=payload)
    assert response.status_code == 201
    goal_id = response.json()["id"]
    assert response.json()["current_value_gbp"] == "123.45"
    assert (
        client.patch(f"/api/goals/{goal_id}", json={"name": "Updated"}).json()["name"] == "Updated"
    )
    for body in (
        {"target_gbp": 0},
        {"annual_return": -1},
        {"name": "  "},
        {"current_value_gbp": None},
        {"target_date": "9999-12-31"},
    ):
        assert client.patch(f"/api/goals/{goal_id}", json=body).status_code == 422
    assert client.delete(f"/api/goals/{goal_id}").status_code == 204
    assert client.patch(f"/api/goals/{goal_id}", json={"name": "Missing"}).status_code == 404


def test_fixture_snapshot_persists_and_caches(client: TestClient) -> None:
    response = client.get("/api/assets/msft/snapshot?period=1mo")
    assert response.status_code == 200
    result = response.json()
    assert result["mode"] == "fixture"
    assert result["stale"] is True
    assert result["history"] and result["quote"]["market_cap"] is None
    market = client.app.state.market  # type: ignore[union-attr]
    market.provider.snapshot = AsyncMock(side_effect=AssertionError("Cache should be used"))
    assert client.get("/api/assets/msft/snapshot?period=1mo").json() == result
    store = client.app.state.store
    assert asyncio.run(store.count("market_snapshots")) == 1
    assert asyncio.run(store.count("historical_prices")) == len(result["history"])
    assert client.get("/api/assets/invalid/snapshot").status_code == 404
    assert client.get("/api/assets/msft/snapshot?period=invalid").status_code == 422


def test_failure_returns_stale_observations_without_inventing_data(client: TestClient) -> None:
    original = client.get("/api/assets/nvda/snapshot?period=1mo").json()
    store = client.app.state.store

    async def expire() -> None:
        key = snapshot_key("nvda", "1mo", "fixture")
        record = await store.get("market_snapshots", key)
        record["retrieved_at"] = datetime.now(UTC) - timedelta(days=1)
        await store.put("market_snapshots", key, record)

    asyncio.run(expire())
    client.app.state.market.provider.snapshot = AsyncMock(  # type: ignore[union-attr]
        side_effect=ProviderError("failure")
    )
    result = client.get("/api/assets/nvda/snapshot?period=1mo")
    assert result.status_code == 200
    assert result.json()["history"] == original["history"]
    assert "Provider unavailable" in result.json()["warnings"][-1]
    assert result.json()["stale"] is True
    assert client.get("/api/assets/googl/snapshot").status_code == 503


def test_dashboard_does_not_fabricate_holdings(client: TestClient) -> None:
    response = client.get("/api/dashboard").json()
    assert response["portfolio_tracking_available"] is True
    assert Decimal(response["portfolio_totals"]["total_value_gbp"]) == 0
    assert response["ai_enabled"] is False
    assert response["monthly_budget_gbp"] == "400.00"
    assert "portfolio_value_gbp" not in response


def test_cached_market_is_not_blocked_by_another_provider_request(client: TestClient) -> None:
    assert client.get("/api/assets/msft/snapshot?period=1mo").status_code == 200
    market = client.app.state.market
    store = client.app.state.store

    async def scenario() -> None:
        started, finish = asyncio.Event(), asyncio.Event()

        async def stalled(*args: object) -> None:
            started.set()
            await finish.wait()
            raise ProviderError("Unavailable")

        market.provider.snapshot = AsyncMock(side_effect=stalled)
        task = asyncio.create_task(market.snapshot(store, ASSETS_BY_ID["nvda"], "1mo", "fixture"))
        await asyncio.wait_for(started.wait(), 1)
        try:
            snapshot, _ = await asyncio.wait_for(
                market.snapshot(store, ASSETS_BY_ID["msft"], "1mo", "fixture"), 0.2
            )
            assert snapshot.history
        finally:
            finish.set()
            with pytest.raises(ProviderError):
                await task

    asyncio.run(scenario())


def test_live_mode_never_reads_fixture_cache(client: TestClient) -> None:
    assert client.get("/api/assets/msft/snapshot?period=1mo").status_code == 200
    market = client.app.state.market
    market.provider.snapshot = AsyncMock(side_effect=ProviderError("Unavailable"))
    with pytest.raises(ProviderError):
        asyncio.run(market.snapshot(client.app.state.store, ASSETS_BY_ID["msft"], "1mo", "live"))
