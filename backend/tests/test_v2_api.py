import asyncio
from unittest.mock import Mock

from fastapi.testclient import TestClient

from backend.tests.conftest import TEST_PASSWORD


def test_pagination_and_global_filters_preserve_listing_identity(client: TestClient) -> None:
    result = client.get("/api/securities?page_size=2&page=1").json()
    assert len(result["items"]) == 2
    assert result["total"] == 18
    assert result["coverage"]["complete_global_coverage"] is False
    assert client.get("/api/securities?country=IN").json()["total"] == 2
    assert client.get("/api/securities?exchange=LSE").json()["total"] == 4
    assert client.get("/api/securities?q=Microsoft").json()["items"][0]["id"] == "msft"
    assert (
        client.get("/api/securities?min_market_cap=10&market_cap_currency=USD").json()["total"] == 0
    )
    assert client.get("/api/securities?page_size=101").status_code == 422


def test_owner_login_and_rate_limit_are_enforced(client: TestClient) -> None:
    assert (
        client.post("/api/auth/login", json={"password": TEST_PASSWORD}).json()["authenticated"]
        is True
    )
    for _ in range(4):
        assert client.post("/api/auth/login", json={"password": "incorrect"}).status_code == 401
    assert client.post("/api/auth/login", json={"password": TEST_PASSWORD}).status_code == 429


def test_risk_limits_validate_and_cash_plan_persists(client: TestClient) -> None:
    assert (
        client.patch(
            "/api/settings", json={"risk_limits": {"maximum_position_pct": 110}}
        ).status_code
        == 422
    )
    job = client.post("/api/plans", json={"portfolio_id": "personal"})
    assert job.status_code == 202
    assert client.get(f"/api/jobs/{job.json()['id']}").json()["status"] == "completed"
    data = client.get("/api/plans/latest").json()["plan"]
    assert data["requires_approval"] is True
    # Fixture-mode evidence can never become a recommendation: everything is retained.
    assert data["cash_retained_gbp"] == "400.00"
    assert [item["action"] for item in data["items"]] == ["WAIT"]
    assert client.get("/api/plans").json()["items"][0]["id"] == data["id"]


def test_ai_unavailable_is_graceful_and_private_data_is_not_returned(client: TestClient) -> None:
    result = client.get("/api/research").json()
    assert len(result["roles"]) == 5
    assert all(not value["configured"] for value in result["providers"])
    assert client.post("/api/research", json={"asset_id": "msft"}).status_code == 503
    assert "password_hash" not in client.get("/api/settings").text
    assert client.get("/api/journal").json()["items"] == []


def test_background_screening_uses_jobs_and_exposes_missing_evidence(
    client: TestClient, monkeypatch: object
) -> None:
    from backend.app.jobs.worker import process_job
    from backend.app.services.workflows import run_workflow

    process_job.send = Mock()  # No Redis or external APIs in normal tests.
    queued = client.post(
        "/api/jobs",
        json={"kind": "screening", "payload": {"strategy": "growth"}, "idempotency_key": "screen"},
    )
    assert queued.status_code == 202
    assert queued.json()["status"] == "queued"
    operation = asyncio.run(
        run_workflow(
            "screening", {"strategy": "growth"}, client.app.state.store, client.app.state.settings
        )
    )
    assert operation["processed"] == 18
    results = client.get("/api/screening?strategy=growth").json()["results"]
    assert len(results) == 18
    assert all(
        value["status"] == "insufficient_data"
        for value in results
        if value["asset"]["asset_type"] == "stock"
    )
    assert all(value["opportunity_score"] is None for value in results)


def test_goal_simulation_api_is_bounded(client: TestClient) -> None:
    response = client.post("/api/goals/1/simulate", json={"simulations": 100, "seed": 7})
    assert response.status_code == 200
    assert response.json()["paths"]
    assert client.post("/api/goals/1/simulate", json={"simulations": 1000000}).status_code == 422
