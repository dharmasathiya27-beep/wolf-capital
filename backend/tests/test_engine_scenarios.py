"""Acceptance scenarios (specification §23) through the real pipeline with TEST FIXTURES."""

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.app.engine.plans import build_plan, record_decision
from backend.app.engine.radar import run_radar
from backend.app.repositories.bootstrap import bootstrap
from backend.app.schemas.portfolio import TransactionCreate
from backend.app.services.portfolio import portfolio_summary, record_transaction
from backend.tests.engine_fixtures import seed_fx, seed_market
from backend.tests.memory_store import MemoryStore

REQUIRED_FIELDS = (
    "ticker",
    "exchange",
    "category",
    "amount_gbp",
    "price",
    "price_currency",
    "price_as_of",
    "thesis",
    "valuation_assessment",
    "risks",
    "sources",
    "estimated_costs",
    "eligibility",
    "alternatives",
    "scores",
    "portfolio_impact",
    "confidence_limitations",
)


async def seeded(fx: bool = True, **kwargs: Any) -> tuple[MemoryStore, datetime]:
    store = MemoryStore()
    await bootstrap(store)
    now = datetime.now(UTC)
    if fx:
        await seed_fx(store, now)
    await seed_market(store, now, **kwargs)
    return store, now


def buys(plan: dict[str, Any]) -> list[dict[str, Any]]:
    return [item for item in plan["items"] if item["action"] in {"BUY", "ACCUMULATE"}]


async def record_plan_purchases(store: MemoryStore, plan: dict[str, Any]) -> None:
    """The owner executes elsewhere, then records the actual trades in the ledger."""
    now = datetime.now(UTC) - timedelta(minutes=5)
    await record_transaction(
        store,
        "personal",
        TransactionCreate(
            kind="deposit", amount=plan["budget_gbp"], occurred_at=now, idempotency_key="dep"
        ),
    )
    for index, item in enumerate(buys(plan)):
        rate = item["fx_to_gbp"]
        currency = item["price_currency"]
        quantity = (item["amount_gbp"] / (item["price"] * rate)).quantize(Decimal("0.000001"))
        await record_transaction(
            store,
            "personal",
            TransactionCreate(
                kind="buy",
                asset_id=item["asset_id"],
                quantity=quantity,
                price=item["price"],
                currency=currency,
                fx_to_gbp=None if currency in {"GBP", "GBX"} else rate,
                fee_gbp=item["estimated_costs"]["dealing_fee_gbp"],
                occurred_at=now + timedelta(seconds=index + 1),
                idempotency_key=f"buy-{index}",
                category=item["category"],
            ),
        )


async def test_initial_400_plan_is_research_backed_constrained_and_complete() -> None:
    store, _ = await seeded()
    plan = await build_plan(store, trigger="initial")
    assert plan["kind"] == "initial"
    assert plan["validation"]["passed"] is True
    total = plan["purchases_gbp"] + plan["estimated_costs_gbp"] + plan["cash_retained_gbp"]
    assert total == Decimal("400.00")
    assert plan["cash_retained_gbp"] >= Decimal("20.00")
    selected = buys(plan)
    assert len(selected) >= 4
    assert {item["category"] for item in selected} >= {"wealth_builder", "growth", "multibagger"}
    for item in selected:
        for field in REQUIRED_FIELDS:
            assert item.get(field) not in (None, "", []), (item["ticker"], field)
        assert item["eligibility"]["status"] == "unverified"  # No broker selected yet.
        if item["category"] != "wealth_builder":
            assert item["amount_gbp"] <= Decimal("40.00")  # 10% position limit.
    assert plan["items"][-1]["action"] == "WAIT"
    journal = await store.find("decision_journal", limit=100)
    journaled = [i for i in plan["items"] if i["action"] in {"BUY", "ACCUMULATE", "WATCH"}]
    assert len(journal) == len(journaled)
    assert all(entry["decision"] == "pending" for entry in journal)


async def test_missing_fx_rejects_foreign_candidates_and_keeps_their_budget_in_cash() -> None:
    store, _ = await seeded(fx=False)
    plan = await build_plan(store)
    reasons = {row["asset_id"]: row["reason"] for row in plan["rejections"]}
    assert "USD→GBP" in reasons["msft"]
    assert {item["price_currency"] for item in buys(plan)} <= {"GBP", "GBX"}
    assert plan["validation"]["passed"] is True


async def test_stale_market_data_produces_an_explicit_no_buy_plan() -> None:
    store, _ = await seeded(age=timedelta(days=10))
    plan = await build_plan(store)
    assert buys(plan) == []
    assert [item["action"] for item in plan["items"]] == ["WAIT"]
    assert plan["cash_retained_gbp"] == Decimal("400.00")
    assert plan["partial"] is True


async def test_approval_and_modification_never_create_trades_or_breach_limits() -> None:
    store, _ = await seeded()
    plan = await build_plan(store)
    stock = next(item for item in buys(plan) if item["category"] == "growth")
    decision = await record_decision(store, plan["id"], stock["id"], "approve", None, "")
    assert decision["executed"] is False
    assert await store.count("transactions") == 0
    summary = await portfolio_summary(store, "personal")
    assert summary["holdings"] == [] and summary["cash_gbp"] == 0
    journal = await store.get("decision_journal", f"rec:{stock['id']}")
    assert journal is not None and journal["decision"] == "approved"
    with pytest.raises(ValueError, match="position limit"):
        await record_decision(store, plan["id"], stock["id"], "modify", Decimal("150"), "")
    modified = await record_decision(store, plan["id"], stock["id"], "modify", Decimal("30"), "")
    assert modified["amount_gbp"] == Decimal("30")
    wait = plan["items"][-1]
    with pytest.raises(ValueError):
        await record_decision(store, plan["id"], wait["id"], "approve", None, "")
    assert await store.count("transactions") == 0


async def test_deterioration_alerts_and_proposes_a_bounded_exit() -> None:
    store, now = await seeded()
    plan = await build_plan(store)
    await record_plan_purchases(store, plan)
    held = {item["asset_id"] for item in buys(plan)}
    assert "avgo" in held
    await seed_market(
        store,
        now,
        fundamentals={
            "avgo": {
                "revenue_growth": -0.2,
                "cash_runway_months": 4.0,
                "free_cash_flow": "-90000000",
                "share_dilution": 0.4,
            }
        },
    )
    summary = await run_radar(store)
    assert summary["alerts_created"] >= 1
    alerts = await store.find("alerts", {"asset_id": "avgo"}, limit=10)
    deterioration = next(a for a in alerts if a["kind"] == "thesis_deterioration")
    assert deterioration["severity"] == "high" and deterioration["urgent"] is True
    assert deterioration["consider_for_next_contribution"] is False
    review = await build_plan(store)
    sale = next(item for item in review["items"] if item["asset_id"] == "avgo")
    assert sale["action"] in {"EXIT", "REDUCE"}
    assert all(item["asset_id"] != "avgo" for item in buys(review))
    assert review["validation"]["passed"] is True
    # Sales are separate from contributions: proceeds are not counted as available cash.
    assert review["funding"]["available_gbp"] == review["funding"]["existing_cash_gbp"] + Decimal(
        400
    )
    assert (await run_radar(store))["alerts_created"] == 0  # Weekly deduplication.


async def test_new_opportunity_is_detected_and_tested_for_portfolio_fit() -> None:
    store, now = await seeded()
    yesterday = (now - timedelta(days=1)).date().isoformat()
    await store.put(
        "screening_history",
        f"live:growth:msft:{yesterday}",
        {
            "mode": "live",
            "strategy": "growth",
            "asset_id": "msft",
            "day": yesterday,
            "status": "insufficient_data",
        },
    )
    await run_radar(store)
    candidate = await store.get("research_candidates", "msft")
    assert candidate is not None and candidate["admissible"] is True
    assert isinstance(candidate["would_be_funded_next_plan"], bool)
    alert = (await store.find("alerts", {"kind": "new_opportunity", "asset_id": "msft"}))[0]
    for field in ("what_changed", "why_it_matters", "evidence", "upside_downside", "next_step"):
        assert alert[field]
    assert alert["consider_for_next_contribution"] == candidate["would_be_funded_next_plan"]


def test_budget_increase_triggers_fresh_assessment_through_a_job(client: TestClient) -> None:
    store = client.app.state.store  # type: ignore[attr-defined]
    asyncio.run(seed_fx(store, datetime.now(UTC)))
    asyncio.run(seed_market(store, datetime.now(UTC)))
    goals_before = client.get("/api/goals").json()
    job = client.post("/api/plans", json={}).json()
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "completed"
    first = asyncio.run(store.find("monthly_investment_plans", limit=1))[0]
    asyncio.run(record_plan_purchases(store, first))
    response = client.patch("/api/settings", json={"monthly_budget_gbp": "800.00"})
    assert response.status_code == 200
    replan = response.json()["replan_job"]
    assert replan is not None
    assert client.get(f"/api/jobs/{replan['id']}").json()["status"] == "completed"
    second = client.get("/api/plans/latest").json()["plan"]
    assert second["trigger"] == "budget_change"
    assert second["budget_gbp"] == "800.00"
    assert "£400.00 to £800.00" in second["changes_from_previous"][0]
    assert second["validation"]["passed"] is True
    actions = {item["action"] for item in second["items"]}
    assert actions & {"ACCUMULATE", "HOLD"}
    first_amounts = {i["asset_id"]: i["amount_gbp"] * 2 for i in buys(first)}
    second_amounts = {
        i["asset_id"]: Decimal(i["amount_gbp"])
        for i in second["items"]
        if i["action"] in {"BUY", "ACCUMULATE"}
    }
    assert second_amounts != first_amounts
    spent = sum(
        Decimal(i["amount_gbp"]) + Decimal(i["estimated_costs"]["total_gbp"])
        for i in second["items"]
        if i["action"] in {"BUY", "ACCUMULATE"}
    )
    assert spent + Decimal(second["cash_retained_gbp"]) == Decimal(
        second["funding"]["available_gbp"]
    )
    goals_after = client.get("/api/goals").json()
    assert Decimal(goals_after[0]["projected_value_gbp"]) > Decimal(
        goals_before[0]["projected_value_gbp"]
    )
    history = asyncio.run(store.find("preference_history", limit=5))
    assert history[0]["fields"] == ["monthly_budget_gbp"]


def test_operational_and_intelligence_endpoints_respond(client: TestClient) -> None:
    store = client.app.state.store  # type: ignore[attr-defined]
    asyncio.run(seed_fx(store, datetime.now(UTC)))
    asyncio.run(seed_market(store, datetime.now(UTC)))
    assert client.post("/api/plans", json={}).status_code == 202
    assert client.post("/api/jobs", json={"kind": "radar"}).status_code == 202
    journal = client.get("/api/journal").json()
    assert journal["items"] and journal["items"][0]["horizons"]["1m"]["status"] == "pending"
    goals = client.get("/api/goals/intelligence").json()
    assert set(goals[0]["scenarios"]) == {"conservative", "base", "optimistic"}
    pipeline = client.get("/api/pipeline").json()
    assert pipeline["job_backend"] == "inline"
    assert pipeline["workflows"]["plan"]["last_success_at"] is not None
    assert pipeline["counts"]["plans"] == 1
    radar = client.get("/api/radar").json()
    assert radar["last_run"]["status"] == "completed"
    alert_id = next(iter(asyncio.run(store.find("alerts", limit=1))), {"id": None})["id"]
    if alert_id:
        updated = client.patch(f"/api/alerts/{alert_id}", json={"status": "acknowledged"})
        assert updated.json()["status"] == "acknowledged"
    imported = client.post(
        "/api/brokers/trading212/instruments",
        json={
            "source": "owner export (test)",
            "instruments": [{"ticker": "VUSA.L", "exchange": "LSE", "fractional": True}],
        },
    ).json()
    assert imported["matched"] == 1
