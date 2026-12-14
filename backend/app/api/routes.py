import asyncio
import re
import secrets
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from backend.app.ai.research import provider_status
from backend.app.analytics.goals import project_goal
from backend.app.analytics.prices import summarize_prices
from backend.app.api.dispatch import submit
from backend.app.core.security import RateLimitExceeded, RateLimitUnavailable, verify_password
from backend.app.core.serialization import public
from backend.app.database.session import get_store
from backend.app.database.store import Document, Store
from backend.app.integrations import AssetDefinition, ProviderError
from backend.app.integrations.schemas import Period
from backend.app.schemas.domain import GoalRecord
from backend.app.schemas.market import AssetSnapshotResponse
from backend.app.schemas.planning import (
    GoalCreate,
    GoalResponse,
    GoalUpdate,
    SettingsResponse,
    SettingsUpdate,
)
from backend.app.services.portfolio import portfolio_summary

router = APIRouter(prefix="/api")
DB = Annotated[Store, Depends(get_store)]


async def preferences(store: Store) -> Document:
    result = await store.get("allocation_preferences", 1)
    if result is None:
        raise HTTPException(503, "Application preferences have not been initialized")
    return result


async def find_asset(store: Store, asset_id: str) -> AssetDefinition:
    record = await store.get("assets", asset_id)
    if record is None:
        raise HTTPException(404, "Asset is outside the configured research universe")
    return AssetDefinition.model_validate(record)


async def goals_for(store: Store) -> list[GoalResponse]:
    budget = (await preferences(store))["monthly_budget_gbp"]
    today = datetime.now(ZoneInfo("Europe/London")).date()
    return [
        project_goal(GoalRecord.model_validate(goal), budget, today)
        for goal in await store.find("financial_goals", sort=[("target_date", 1)], limit=50)
    ]


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=1, max_length=1024)


@router.post("/auth/login")
async def login(body: Login, request: Request, store: DB) -> dict[str, Any]:
    try:
        await request.app.state.rate.check("owner-login", 5, 300)
    except RateLimitExceeded as exc:
        raise HTTPException(429, "Too many login attempts. Retry in five minutes.") from exc
    except RateLimitUnavailable as exc:
        raise HTTPException(503, "Login protection service unavailable") from exc
    account = await store.get("users", "owner")
    if not account or not account.get("password_hash"):
        raise HTTPException(503, "Owner login is not configured. Run the environment setup script.")
    if not await asyncio.to_thread(verify_password, body.password, account["password_hash"]):
        raise HTTPException(401, "Incorrect password")
    return {"authenticated": True, "user": {"id": "owner", "name": "Owner"}}


@router.get("/dashboard")
async def dashboard(request: Request, store: DB) -> dict[str, Any]:
    summary = await portfolio_summary(store, "personal")
    return {
        "monthly_budget_gbp": f"{(await preferences(store))['monthly_budget_gbp']:.2f}",
        "market_mode": request.app.state.settings.market_data_mode,
        "ai_enabled": any(
            item["configured"] for item in provider_status(request.app.state.settings)
        ),
        "watchlist_count": await store.count("watchlists"),
        "goals": [goal.model_dump(mode="json") for goal in await goals_for(store)],
        "portfolio_tracking_available": True,
        "portfolio_totals": public(
            {
                key: summary[key]
                for key in ("total_value_gbp", "cash_gbp", "total_invested_gbp", "total_pnl_gbp")
            }
        ),
        "coverage": await coverage_data(store),
        "pending_jobs": await store.count(
            "job_executions", {"status": {"$in": ["queued", "running"]}}
        ),
    }


@router.get("/assets", response_model=list[AssetDefinition])
async def assets(store: DB, q: str = Query(default="", max_length=100)) -> list[AssetDefinition]:
    filters = (
        {
            "$or": [
                {"name": {"$regex": re.escape(q.strip()), "$options": "i"}},
                {"ticker": {"$regex": re.escape(q.strip()), "$options": "i"}},
            ]
        }
        if q.strip()
        else {}
    )
    values = await store.find("assets", filters, sort=[("name", 1)], limit=100)
    return [AssetDefinition.model_validate(item) for item in values]


@router.get("/assets/{asset_id}/snapshot", response_model=AssetSnapshotResponse)
async def asset_snapshot(
    asset_id: str, request: Request, store: DB, period: Period = "1y"
) -> dict[str, Any]:
    asset = await find_asset(store, asset_id)
    try:
        snapshot, stale = await request.app.state.market.snapshot(
            store, asset, period, request.app.state.settings.market_data_mode
        )
    except ProviderError as exc:
        raise HTTPException(
            503, "Market provider unavailable. No observations were invented."
        ) from exc
    return {
        "asset": asset.model_dump(),
        **snapshot.model_dump(mode="json"),
        "stale": stale,
        "indicators": summarize_prices(
            snapshot.history, 365 if asset.asset_type == "crypto" else 252
        ),
    }


class WatchlistCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: str = Field(min_length=1, max_length=100)


@router.get("/watchlist", response_model=list[AssetDefinition])
async def watchlist(store: DB) -> list[AssetDefinition]:
    entries = await store.find("watchlists", sort=[("created_at", 1)], limit=500)
    result = []
    for entry in entries:
        asset = await store.get("assets", entry["asset_id"])
        if asset:
            result.append(AssetDefinition.model_validate(asset))
    return result


@router.post("/watchlist", response_model=AssetDefinition)
async def add_watchlist(body: WatchlistCreate, store: DB) -> AssetDefinition:
    asset = await find_asset(store, body.asset_id)
    await store.put(
        "watchlists",
        asset.id,
        {"asset_id": asset.id, "created_at": datetime.now(UTC)},
        if_absent=True,
    )
    return asset


@router.delete("/watchlist/{asset_id}", status_code=204)
async def remove_watchlist(asset_id: str, store: DB) -> Response:
    await store.delete("watchlists", asset_id)
    return Response(status_code=204)


@router.get("/settings", response_model=SettingsResponse)
async def settings(request: Request, store: DB) -> SettingsResponse:
    config = request.app.state.settings
    record = await preferences(store)
    record["providers"] = provider_status(config)
    record["schedules"] = {
        "daily": config.schedule_daily,
        "weekly": config.schedule_weekly,
        "monthly": config.schedule_monthly,
        "timezone": config.scheduler_timezone,
    }
    return SettingsResponse.model_validate(record)


@router.patch("/settings", response_model=SettingsResponse)
async def update_settings(
    body: SettingsUpdate, request: Request, store: DB, background: BackgroundTasks
) -> SettingsResponse:
    record = await preferences(store)
    changes = body.model_dump(exclude_unset=True)
    now = datetime.now(UTC)
    changed = {key for key, value in changes.items() if public(record.get(key)) != public(value)}
    if changed:
        # Owner-made changes only; the engines never write these preferences themselves.
        await store.put(
            "preference_history",
            f"{now.isoformat()}:{secrets.token_hex(4)}",
            {
                "changed_at": now,
                "fields": sorted(changed),
                "previous": {key: record.get(key) for key in changed},
                "current": {key: changes[key] for key in changed},
            },
        )
    record.update(changes, updated_at=now)
    await store.put("allocation_preferences", 1, record)
    response = SettingsResponse.model_validate(record)
    replan = changed & {"monthly_budget_gbp", "allocation", "risk_limits", "broker", "restrictions"}
    if replan:
        # A budget or risk change triggers a fresh assessment, never a scaled copy.
        response.replan_job = await submit(
            request,
            store,
            background,
            "plan",
            {
                "portfolio_id": "personal",
                "trigger": "budget_change" if "monthly_budget_gbp" in replan else "manual",
            },
            f"settings:{now.isoformat()}",
        )
    return response


@router.get("/goals", response_model=list[GoalResponse])
async def goals(store: DB) -> list[GoalResponse]:
    return await goals_for(store)


@router.post("/goals", response_model=GoalResponse, status_code=201)
async def create_goal(body: GoalCreate, store: DB) -> GoalResponse:
    if await store.count("financial_goals") >= 50:
        raise HTTPException(422, "Maximum 50 planning goals")
    key = await store.next_id("financial_goals")
    record = GoalRecord(id=key, **body.model_dump())
    await store.put("financial_goals", key, record.model_dump())
    return project_goal(
        record,
        (await preferences(store))["monthly_budget_gbp"],
        datetime.now(ZoneInfo("Europe/London")).date(),
    )


@router.patch("/goals/{goal_id}", response_model=GoalResponse)
async def update_goal(goal_id: int, body: GoalUpdate, store: DB) -> GoalResponse:
    existing = await store.get("financial_goals", goal_id)
    if existing is None:
        raise HTTPException(404, "Goal not found")
    existing.update(body.model_dump(exclude_unset=True))
    record = GoalRecord.model_validate(existing)
    await store.put("financial_goals", goal_id, record.model_dump())
    return project_goal(
        record,
        (await preferences(store))["monthly_budget_gbp"],
        datetime.now(ZoneInfo("Europe/London")).date(),
    )


@router.delete("/goals/{goal_id}", status_code=204)
async def delete_goal(goal_id: int, store: DB) -> Response:
    if not await store.delete("financial_goals", goal_id):
        raise HTTPException(404, "Goal not found")
    return Response(status_code=204)


async def coverage_data(store: Store) -> dict[str, Any]:
    values = await store.find("assets", limit=100000)
    return {
        "total_assets": len(values),
        "priced_assets": sum(item.get("last_successful_update") is not None for item in values),
        "exchanges": sorted({item["exchange"] for item in values}),
        "countries": sorted({item["country"] for item in values}),
        "sectors": sorted({item["sector"] for item in values if item.get("sector")}),
        "complete_global_coverage": False,
        "last_successful_update": max(
            (
                item["last_successful_update"]
                for item in values
                if item.get("last_successful_update")
            ),
            default=None,
        ),
        "limitations": [
            "Catalog coverage is limited to imported and configured listings.",
            "A public listing does not establish access through your broker.",
        ],
    }


@router.get("/universe/coverage")
async def coverage(store: DB) -> Any:
    return public(await coverage_data(store))


@router.get("/securities")
async def securities(
    store: DB,
    q: str = Query(default="", max_length=100),
    exchange: str | None = None,
    country: str | None = None,
    sector: str | None = None,
    asset_type: str | None = None,
    min_market_cap: Annotated[Decimal | None, Query(ge=0)] = None,
    market_cap_currency: str = "USD",
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=20, ge=1, le=100),
) -> Any:
    filters: dict[str, Any] = {}
    if q.strip():
        filters["$or"] = [
            {"name": {"$regex": re.escape(q.strip()), "$options": "i"}},
            {"ticker": {"$regex": re.escape(q.strip()), "$options": "i"}},
        ]
    for name, value in (
        ("exchange", exchange),
        ("country", country),
        ("sector", sector),
        ("asset_type", asset_type),
    ):
        if value:
            filters[name] = value
    if min_market_cap is not None:
        filters["market_cap"] = {"$gte": min_market_cap}
        filters["market_cap_currency"] = market_cap_currency.upper()
    items = await store.find(
        "assets",
        filters,
        sort=[("name", 1), ("id", 1)],
        limit=page_size,
        skip=(page - 1) * page_size,
    )
    info = await coverage_data(store)
    info["exchanges"], info["countries"] = len(info["exchanges"]), len(info["countries"])
    return public(
        {
            "items": [AssetDefinition.model_validate(item) for item in items],
            "total": await store.count("assets", filters),
            "page": page,
            "page_size": page_size,
            "coverage": info,
        }
    )
