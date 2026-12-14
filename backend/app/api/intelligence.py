import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from backend.app.ai.research import ROLES, provider_status
from backend.app.analytics.goal_intelligence import goal_intelligence
from backend.app.analytics.simulation import SimulationRequest, simulate_goal
from backend.app.api.dispatch import submit
from backend.app.core.serialization import public
from backend.app.database.session import get_store
from backend.app.database.store import Store
from backend.app.engine.journal import BENCHMARKS, evaluate_entry, summarise
from backend.app.engine.plans import plan_with_decisions, record_decision
from backend.app.jobs.service import KINDS, cancel_job
from backend.app.schemas.domain import GoalRecord
from backend.app.schemas.portfolio import PortfolioCreate, TransactionCreate
from backend.app.screeners import STRATEGIES
from backend.app.services.market import latest_snapshot
from backend.app.services.portfolio import create_portfolio, portfolio_summary, record_transaction

router = APIRouter()
DB = Annotated[Store, Depends(get_store)]
NAMES = {
    "wealth_builder": "Wealth Builder",
    "growth": "Growth Engine",
    "turnaround": "Turnaround Hunter",
    "emerging_growth": "Emerging Growth Hunter",
    "small_cap": "Undervalued Small-Cap Hunter",
    "moonshot": "Moonshot Hunter",
    "crypto": "Cryptocurrency Intelligence",
}


class JobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str
    payload: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str = Field(default_factory=lambda: uuid4().hex, min_length=1, max_length=120)


async def queue(
    request: Request, store: Store, body: JobCreate, background: BackgroundTasks
) -> Any:
    if body.kind not in KINDS:
        raise HTTPException(422, "Unknown job kind")
    if body.payload.get("strategy") and body.payload["strategy"] not in STRATEGIES:
        raise HTTPException(422, "Unknown screening strategy")
    if "asset_ids" in body.payload and (
        not isinstance(body.payload["asset_ids"], list)
        or len(body.payload["asset_ids"]) > 100
        or not all(isinstance(value, str) for value in body.payload["asset_ids"])
    ):
        raise HTTPException(422, "Provide at most one hundred asset IDs")
    return await submit(request, store, background, body.kind, body.payload, body.idempotency_key)


@router.post("/jobs", status_code=202)
async def start_job(
    body: JobCreate, request: Request, store: DB, background: BackgroundTasks
) -> Any:
    return await queue(request, store, body, background)


@router.post("/jobs/{job_id}/cancel")
async def cancel(job_id: str, store: DB) -> Any:
    record = await cancel_job(store, job_id)
    if record is None:
        raise HTTPException(404, "Job not found")
    return public(record)


@router.get("/jobs")
async def jobs(store: DB) -> Any:
    return public(
        {"items": await store.find("job_executions", sort=[("created_at", -1)], limit=100)}
    )


@router.get("/jobs/{job_id}")
async def job(job_id: str, store: DB) -> Any:
    record = await store.get("job_executions", job_id)
    if record is None:
        raise HTTPException(404, "Job not found")
    return public(record)


@router.get("/screening")
async def screening(request: Request, store: DB, strategy: str = "growth") -> Any:
    if strategy not in STRATEGIES:
        raise HTTPException(422, "Unknown strategy")
    records = await store.find(
        "screening_results",
        {"strategy": strategy, "mode": request.app.state.settings.market_data_mode},
        sort=[("opportunity_score", -1)],
        limit=100,
    )
    return public(
        {
            "strategy": {
                "id": strategy,
                "name": NAMES[strategy],
                "description": "Deterministic evidence checklist; missing fields prevent a "
                "positive opportunity score.",
            },
            "results": records,
            "coverage": {
                "total_assets": await store.count("assets"),
                "priced_assets": len(
                    {
                        item["asset_id"]
                        for item in await store.find(
                            "market_snapshots", {"mode": "live"}, limit=100000
                        )
                    }
                ),
                "evaluated_assets": len(records),
                "complete_global_coverage": False,
            },
            "latest_run": max((value["as_of"] for value in records), default=None),
        }
    )


class ResearchCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: str = Field(min_length=1, max_length=100)
    provider: Literal["openai", "claude", "gemini"] | None = None


@router.get("/research")
async def research(request: Request, store: DB) -> Any:
    return public(
        {
            "items": await store.find("ai_research_reports", sort=[("created_at", -1)], limit=100),
            "providers": provider_status(request.app.state.settings),
            "roles": ROLES,
        }
    )


@router.post("/research", status_code=202)
async def create_research(
    body: ResearchCreate, request: Request, store: DB, background: BackgroundTasks
) -> Any:
    config = request.app.state.settings
    selected = body.provider or config.ai_provider
    if not any(item["id"] == selected and item["configured"] for item in provider_status(config)):
        raise HTTPException(
            503,
            "Configure an AI provider key and model on the server. "
            "Deterministic tools remain available.",
        )
    if await store.get("assets", body.asset_id) is None:
        raise HTTPException(404, "Asset not found")
    return await queue(
        request,
        store,
        JobCreate(kind="research", payload={"asset_id": body.asset_id, "provider": selected}),
        background,
    )


async def price_series(store: Store, asset_id: str) -> list[tuple[Any, Decimal]]:
    rows = await store.find(
        "historical_prices", {"asset_id": asset_id, "mode": "live"}, sort=[("date", 1)], limit=5000
    )
    series: dict[Any, Decimal] = {}
    for row in rows:
        day = row["date"]
        series[day if not isinstance(day, str) else datetime.fromisoformat(day).date()] = Decimal(
            row["close"]
        )
    return sorted(series.items())


@router.get("/journal")
async def journal(store: DB) -> Any:
    """Every journaled idea with point-in-time horizon results; failures are never hidden."""
    entries = await store.find("decision_journal", sort=[("created_at", -1)], limit=200)
    today = datetime.now(UTC).date()
    cache: dict[str, list[tuple[Any, Decimal]]] = {}
    for entry in entries:
        current = await latest_snapshot(store, entry["asset_id"])
        original = entry.get("price_at_analysis")
        if (
            current
            and original
            and current.quote.currency == entry["price_currency"]
            and current.quote.as_of > entry["created_at"]
        ):
            entry["subsequent_performance"] = {
                "price_return": str(current.quote.price / original - 1)
                if current.quote.price is not None
                else None,
                "as_of": current.quote.as_of,
                "source": current.quote.source,
                "limitation": "Price-only comparison, excludes FX, costs, dividends and "
                "unobserved periods.",
            }
        if entry.get("kind") == "recommendation":
            asset = await store.get("assets", entry["asset_id"]) or {}
            category = next(
                (
                    item.get("category")
                    for item in [
                        await store.get("investment_recommendations", entry["recommendation_id"])
                    ]
                    if item
                ),
                None,
            ) or ("crypto" if asset.get("asset_type") == "crypto" else "growth")
            benchmark_id = BENCHMARKS.get(category, "vwrl-l")
            for key in (entry["asset_id"], benchmark_id):
                if key not in cache:
                    cache[key] = await price_series(store, key)
            entry["benchmark"] = benchmark_id
            entry["horizons"] = evaluate_entry(
                entry, cache[entry["asset_id"]], cache[benchmark_id], today
            )
    return public({"items": entries, "summary": summarise(entries)})


@router.get("/portfolios")
async def portfolios(store: DB) -> Any:
    return public(await store.find("portfolios", sort=[("created_at", 1)], limit=100))


@router.post("/portfolios", status_code=201)
async def new_portfolio(body: PortfolioCreate, store: DB) -> Any:
    if await store.count("portfolios") >= 100:
        raise HTTPException(422, "Maximum one hundred portfolios")
    return public(await create_portfolio(store, body.name))


@router.get("/portfolios/{portfolio_id}/transactions")
async def transactions(portfolio_id: str, store: DB) -> Any:
    if await store.get("portfolios", portfolio_id) is None:
        raise HTTPException(404, "Portfolio not found")
    return public(
        await store.find(
            "transactions",
            {"portfolio_id": portfolio_id},
            sort=[("occurred_at", -1), ("sequence", -1)],
            limit=1000,
        )
    )


@router.post("/portfolios/{portfolio_id}/transactions", status_code=201)
async def add_transaction(portfolio_id: str, body: TransactionCreate, store: DB) -> Any:
    if body.asset_id and await store.get("assets", body.asset_id) is None:
        raise HTTPException(404, "Asset not found")
    try:
        return public(await record_transaction(store, portfolio_id, body))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/portfolios/{portfolio_id}/summary")
async def summary(portfolio_id: str, store: DB) -> Any:
    try:
        return public(await portfolio_summary(store, portfolio_id))
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


class PlanCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    portfolio_id: str | None = "personal"
    contribution_deposited: bool = False
    idempotency_key: str = Field(default_factory=lambda: uuid4().hex, min_length=1, max_length=120)


@router.post("/plans", status_code=202)
async def create_plan(
    body: PlanCreate, request: Request, store: DB, background: BackgroundTasks
) -> Any:
    """Queue a fresh assessment. The plan exists only once the job has completed."""
    payload = {
        "portfolio_id": body.portfolio_id,
        "trigger": "manual",
        "contribution_deposited": body.contribution_deposited,
    }
    return await submit(request, store, background, "plan", payload, body.idempotency_key)


def plan_summary(plan: dict[str, Any]) -> dict[str, Any]:
    return {
        key: plan.get(key)
        for key in (
            "id",
            "version",
            "created_at",
            "trigger",
            "kind",
            "budget_gbp",
            "purchases_gbp",
            "estimated_costs_gbp",
            "cash_retained_gbp",
            "partial",
            "changes_from_previous",
        )
    } | {
        "recommendations": sum(i["action"] in {"BUY", "ACCUMULATE"} for i in plan["items"]),
    }


@router.get("/plans")
async def plans(store: DB) -> Any:
    records = await store.find("monthly_investment_plans", sort=[("created_at", -1)], limit=50)
    return public({"items": [plan_summary(record) for record in records]})


@router.get("/plans/latest")
async def latest_plan(store: DB) -> Any:
    records = await store.find("monthly_investment_plans", sort=[("created_at", -1)], limit=1)
    return public({"plan": await plan_with_decisions(store, records[0]) if records else None})


@router.get("/plans/{plan_id}")
async def plan_detail(plan_id: str, store: DB) -> Any:
    record = await store.get("monthly_investment_plans", plan_id)
    if record is None:
        raise HTTPException(404, "Plan not found")
    return public(await plan_with_decisions(store, record))


class DecisionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject", "modify"]
    amount_gbp: Decimal | None = Field(
        default=None, ge=0, le=Decimal("1000000000"), decimal_places=2
    )
    note: str = Field(default="", max_length=1000)


@router.post("/plans/{plan_id}/items/{item_id}/decision", status_code=201)
async def decide(plan_id: str, item_id: str, body: DecisionCreate, store: DB) -> Any:
    try:
        return public(
            await record_decision(
                store, plan_id, item_id, body.decision, body.amount_gbp, body.note
            )
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/radar")
async def radar(store: DB) -> Any:
    runs = await store.find(
        "job_executions",
        {"kind": "radar", "status": "completed"},
        sort=[("completed_at", -1)],
        limit=1,
    )
    return public(
        {
            "alerts": await store.find(
                "alerts", {"status": "open"}, sort=[("created_at", -1)], limit=100
            ),
            "candidates": await store.find(
                "research_candidates", sort=[("detected_at", -1)], limit=100
            ),
            "last_run": runs[0] if runs else None,
        }
    )


@router.get("/alerts")
async def alerts(store: DB, status: Literal["open", "acknowledged", "dismissed"] = "open") -> Any:
    return public(
        {"items": await store.find("alerts", {"status": status}, sort=[("created_at", -1)])}
    )


class AlertUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["acknowledged", "dismissed", "open"]


@router.patch("/alerts/{alert_id}")
async def update_alert(alert_id: str, body: AlertUpdate, store: DB) -> Any:
    record = await store.get("alerts", alert_id)
    if record is None:
        raise HTTPException(404, "Alert not found")
    record.update(status=body.status, status_changed_at=datetime.now(UTC))
    await store.put("alerts", alert_id, record)
    return public(record)


class InstrumentRow(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    isin: str | None = Field(default=None, pattern=r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
    ticker: str | None = Field(default=None, max_length=30)
    exchange: str | None = Field(default=None, max_length=60)
    broker_symbol: str | None = Field(default=None, max_length=60)
    tradable: bool = True
    fractional: bool | None = None
    minimum_order_gbp: Decimal | None = Field(default=None, ge=0, le=100000)
    isa_eligible: bool | None = None


class InstrumentImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(min_length=1, max_length=200)
    instruments: list[InstrumentRow] = Field(min_length=1, max_length=5000)


@router.post("/brokers/{broker_id}/instruments", status_code=201)
async def import_instruments(broker_id: str, body: InstrumentImport, store: DB) -> Any:
    """Import the owner's broker instrument export. Matches ISIN first, then ticker+exchange."""
    if broker_id not in {"trading212", "investengine", "freetrade", "other"}:
        raise HTTPException(422, "Unknown broker")
    now = datetime.now(UTC)
    matched, unmatched = 0, []
    for row in body.instruments:
        filters: dict[str, Any] = (
            {"isin": row.isin}
            if row.isin
            else {"ticker": row.ticker, "exchange": row.exchange}
            if row.ticker and row.exchange
            else {}
        )
        assets = await store.find("assets", filters, limit=2) if filters else []
        if len(assets) != 1:
            unmatched.append(row.isin or f"{row.ticker}:{row.exchange}")
            continue
        asset = assets[0]
        await store.put(
            "broker_instruments",
            f"{broker_id}:{asset['id']}",
            {
                "broker_id": broker_id,
                "asset_id": asset["id"],
                **row.model_dump(),
                "source": body.source,
                "imported_at": now,
            },
        )
        matched += 1
    return public(
        {
            "matched": matched,
            "unmatched": unmatched[:200],
            "unmatched_count": len(unmatched),
            "note": "Unmatched rows need the security in the master first (ISIN or "
            "ticker+exchange). Once any instrument is imported for a broker, securities "
            "missing from the list are treated as unavailable at that broker.",
        }
    )


@router.get("/backtests")
async def backtests(store: DB) -> Any:
    rows = await store.find("strategy_evaluations", sort=[("created_at", -1)], limit=50)
    for row in rows:
        row.pop("decisions", None)
    return public({"items": rows})


@router.get("/pipeline")
async def pipeline(request: Request, store: DB) -> Any:
    """Operational view: latest job per workflow, provider status and data freshness."""
    latest: dict[str, Any] = {}
    for kind in sorted(KINDS):
        rows = await store.find(
            "job_executions", {"kind": kind}, sort=[("created_at", -1)], limit=1
        )
        success = await store.find(
            "job_executions",
            {"kind": kind, "status": "completed"},
            sort=[("completed_at", -1)],
            limit=1,
        )
        latest[kind] = {
            "latest": rows[0] if rows else None,
            "last_success_at": success[0]["completed_at"] if success else None,
        }
    fx = await store.find("fx_rates", sort=[("date", -1)], limit=1)
    screening = await store.find(
        "screening_results", {"mode": "live"}, sort=[("as_of", -1)], limit=1
    )
    return public(
        {
            "job_backend": request.app.state.settings.job_backend,
            "market_data_mode": request.app.state.settings.market_data_mode,
            "workflows": latest,
            "providers": await store.find("market_data_metadata", limit=50),
            "latest_fx_date": fx[0]["date"] if fx else None,
            "latest_live_screen": screening[0]["as_of"] if screening else None,
            "counts": {
                "assets": await store.count("assets"),
                "live_snapshots": await store.count("market_snapshots", {"mode": "live"}),
                "financial_statements": await store.count("financial_statements"),
                "live_screening_results": await store.count("screening_results", {"mode": "live"}),
                "fx_rates": await store.count("fx_rates"),
                "plans": await store.count("monthly_investment_plans"),
                "open_alerts": await store.count("alerts", {"status": "open"}),
            },
        }
    )


@router.get("/goals/intelligence")
async def goals_intelligence(
    store: DB, contribution_growth: float = Query(0.10, ge=0, le=1)
) -> Any:
    preferences = await store.get("allocation_preferences", 1)
    assert preferences is not None
    tracked = contributions = None
    if await store.get("portfolios", "personal") is not None:
        summary = await portfolio_summary(store, "personal")
        if summary["contribution_count"] and summary["total_value_gbp"] is not None:
            tracked = summary["total_value_gbp"]
            contributions = summary["total_invested_gbp"]
    today = datetime.now(ZoneInfo("Europe/London")).date()
    return public(
        [
            goal_intelligence(
                GoalRecord.model_validate(goal).model_dump(),
                preferences["monthly_budget_gbp"],
                today,
                tracked,
                contributions,
                Decimal(str(contribution_growth)),
            )
            for goal in await store.find("financial_goals", sort=[("target_date", 1)], limit=50)
        ]
    )


@router.post("/goals/{goal_id}/simulate")
async def simulate(goal_id: int, body: SimulationRequest, store: DB) -> Any:
    record = await store.get("financial_goals", goal_id)
    if record is None:
        raise HTTPException(404, "Goal not found")
    settings = await store.get("allocation_preferences", 1)
    assert settings is not None
    return await asyncio.to_thread(
        simulate_goal,
        GoalRecord.model_validate(record),
        settings["monthly_budget_gbp"],
        body,
        datetime.now(ZoneInfo("Europe/London")).date(),
    )
