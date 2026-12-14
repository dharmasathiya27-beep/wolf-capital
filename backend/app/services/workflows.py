"""Bounded background workflows. HTTP handlers enqueue scans rather than run them."""

import asyncio
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast
from uuid import uuid4

import httpx

from backend.app.ai.research import generate_research
from backend.app.analytics.goals import project_goal
from backend.app.analytics.lake import ParquetLake
from backend.app.analytics.prices import summarize_prices
from backend.app.core.config import Settings
from backend.app.core.serialization import public
from backend.app.database.store import Store
from backend.app.engine.backtest import run_backtest
from backend.app.engine.plans import build_plan
from backend.app.engine.radar import record_history, run_radar
from backend.app.integrations import AssetDefinition, MarketDataService, ProviderError
from backend.app.integrations.catalog import CATALOG
from backend.app.integrations.fx import FXProvider
from backend.app.integrations.news import OfficialNewsProvider
from backend.app.integrations.schemas import Period
from backend.app.integrations.sec import SECProvider
from backend.app.schemas.domain import GoalRecord
from backend.app.screeners import STRATEGIES, evaluate, rules_hash, strategy_catalog
from backend.app.security_master import qualified_id
from backend.app.services.market import MarketRepository, fx_at, latest_snapshot
from backend.app.services.portfolio import portfolio_summary


async def update_universe(
    store: Store, config: Settings, payload: dict[str, Any]
) -> dict[str, Any]:
    assets = list(CATALOG)
    source = "Configured reference catalog; listing status remains unverified"
    if payload.get("securities"):
        assets = [AssetDefinition.model_validate(value) for value in payload["securities"][:100]]
        source = "Owner-provided reference metadata"
    elif payload.get("directory") == "sec":
        if "@" not in config.sec_user_agent:
            raise ValueError("SEC directory import requires SEC_USER_AGENT with a contact email")
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            response = await client.get(
                "https://www.sec.gov/files/company_tickers_exchange.json",
                headers={"User-Agent": config.sec_user_agent},
            )
            response.raise_for_status()
            data = response.json()
        fields = data["fields"]
        assets = []
        for row in data["data"][:10000]:
            values = dict(zip(fields, row, strict=True))
            exchange = str(values.get("exchange", ""))
            mic = {"Nasdaq": "XNAS", "NYSE": "XNYS", "NYSE American": "XASE"}.get(exchange)
            if not mic:
                continue
            ticker = values["ticker"]
            existing = await store.find("assets", {"ticker": ticker, "mic": mic}, limit=1)
            key = existing[0]["id"] if existing else qualified_id(mic, ticker)
            assets.append(
                AssetDefinition(
                    id=key,
                    ticker=ticker,
                    name=values["name"],
                    asset_type="stock",
                    currency="USD",
                    exchange="NASDAQ" if mic == "XNAS" else exchange,
                    country="US",
                    mic=mic,
                    cik=str(values["cik"]).zfill(10),
                    listing_status="listed",
                )
            )
        source = "https://www.sec.gov/files/company_tickers_exchange.json"
    now = datetime.now(UTC)
    for asset in assets:
        current = await store.get("assets", asset.id)
        document = asset.model_dump()
        if current:
            document = {**document, **current}
        document.update(reference_source=source, reference_retrieved_at=now)
        await store.put("assets", asset.id, document)
        await store.put(
            "exchanges",
            asset.exchange,
            {"name": asset.exchange, "mic": asset.mic, "source": source},
            if_absent=True,
        )
    return {
        "catalogued": len(assets),
        "total_assets": await store.count("assets"),
        "source": source,
        "complete_global_coverage": False,
        "limitation": "Directory coverage and supported provider data vary by "
        "exchange and listing.",
    }


def summarize_plan(plan: dict[str, Any]) -> dict[str, Any]:
    return cast(
        dict[str, Any],
        public(
            {
                "plan_id": plan["id"],
                "version": plan["version"],
                "budget_gbp": plan["budget_gbp"],
                "purchases_gbp": plan["purchases_gbp"],
                "estimated_costs_gbp": plan["estimated_costs_gbp"],
                "cash_retained_gbp": plan["cash_retained_gbp"],
                "recommendations": sum(
                    item["action"] in {"BUY", "ACCUMULATE"} for item in plan["items"]
                ),
                "partial": plan["partial"],
                "validation_passed": plan["validation"]["passed"],
            }
        ),
    )


async def refresh_fx(store: Store, config: Settings, payload: dict[str, Any]) -> dict[str, Any]:
    """ECB reference rates for every non-GBP currency in the universe (or backfill)."""
    currencies = sorted(
        {asset["currency"] for asset in await store.find("assets", limit=100000)}
        - {"GBP", "GBX", "GBp"}
        | {"USD", "EUR"}
    )
    provider = FXProvider(config.fx_provider_url)
    try:
        if payload.get("start"):
            start = date.fromisoformat(str(payload["start"]))
            end = date.fromisoformat(str(payload.get("end") or datetime.now(UTC).date()))
            documents = await provider.history(currencies, start, end)
        else:
            documents = await provider.latest(currencies)
    finally:
        await provider.aclose()
    for document in documents:
        key = f"ecb:{document['currency']}:{document['date'].date().isoformat()}"
        await store.put("fx_rates", key, document)
    return {
        "rates_stored": len(documents),
        "currencies": currencies,
        "unsupported": sorted(set(currencies) - {d["currency"] for d in documents}),
        "source": "ECB reference rates via Frankfurter",
    }


async def backtest_workflow(store: Store, payload: dict[str, Any]) -> dict[str, Any]:
    """Monthly walk-forward evaluation over stored live history; result is versioned."""
    strategy = payload.get("strategy", "wealth_builder")
    if strategy not in STRATEGIES:
        raise ValueError("Unknown strategy")
    types = STRATEGIES[strategy]["types"]
    universe = []
    for record in await store.find("assets", limit=100000):
        if record["asset_type"] not in types:
            continue
        snapshot = await latest_snapshot(store, record["id"], "live")
        if snapshot is not None:
            universe.append((AssetDefinition.model_validate(record), snapshot))
    if not universe:
        raise ValueError("No stored live history for this strategy's asset types")
    benchmark = await latest_snapshot(store, payload.get("benchmark", "vwrl-l"), "live")
    first = min(snapshot.history[0].date for _, snapshot in universe)
    last = max(snapshot.history[-1].date for _, snapshot in universe)
    dates = []
    cursor = first + timedelta(days=90)
    while cursor <= last:
        dates.append(cursor)
        cursor += timedelta(days=30)
    if len(dates) < 2:
        raise ValueError("Stored history is too short for a walk-forward evaluation")
    result = run_backtest(strategy, universe, benchmark, dates)
    identifier = f"{strategy}:{rules_hash(strategy)}:{datetime.now(UTC).isoformat()}"
    await store.put(
        "strategy_evaluations",
        identifier,
        {**result, "rules_hash": rules_hash(strategy), "created_at": datetime.now(UTC)},
    )
    return cast(dict[str, Any], public({"evaluation_id": identifier, **result}))


async def run_workflow(
    kind: str, payload: dict[str, Any], store: Store, config: Settings
) -> dict[str, Any]:
    if kind == "universe":
        return await update_universe(store, config, payload)
    if kind == "research":
        record = await generate_research(
            store, config, payload["asset_id"], payload.get("provider")
        )
        return {"report_id": record["id"], "asset_id": record["asset_id"]}
    if kind in {"portfolio", "monthly"}:
        portfolios = await store.find("portfolios", limit=100)
        summaries = []
        for portfolio in portfolios:
            summary = await portfolio_summary(store, portfolio["id"])
            key = f"{portfolio['id']}:{datetime.now(UTC).date()}"
            await store.put("historical_valuations", key, summary)
            summaries.append(summary)
        if kind == "monthly":
            preference = await store.get("allocation_preferences", 1)
            assert preference is not None
            goals = [
                project_goal(
                    GoalRecord.model_validate(record),
                    preference["monthly_budget_gbp"],
                    datetime.now(UTC).date(),
                )
                for record in await store.find("financial_goals", limit=50)
            ]
            plans = [
                summarize_plan(await build_plan(store, portfolio_id="personal", trigger="monthly"))
            ]
            return cast(
                dict[str, Any],
                public(
                    {
                        "portfolios": summaries,
                        "goals": goals,
                        "plans": plans,
                        "ai_invocations": 0,
                        "limitations": ["Deterministic monthly review, no automatic trade."],
                    }
                ),
            )
        return cast(dict[str, Any], public({"portfolios": summaries}))
    if kind == "plan":
        plan = await build_plan(
            store,
            portfolio_id=payload.get("portfolio_id", "personal"),
            trigger=payload.get("trigger", "manual"),
            contribution_deposited=bool(payload.get("contribution_deposited", False)),
        )
        return summarize_plan(plan)
    if kind == "radar":
        return await run_radar(store)
    if kind == "backtest":
        return await backtest_workflow(store, payload)
    if kind == "fx":
        return await refresh_fx(store, config, payload)
    if kind == "news":
        news = OfficialNewsProvider(config.sec_user_agent)
        try:
            articles = await news.collect()
            news_assets = await store.find("assets", limit=10000)
            for article in articles:
                title = article["title"].casefold()
                article["asset_ids"] = [
                    asset["id"] for asset in news_assets if asset["name"].casefold() in title
                ]
                await store.put("news", article["id"], article, if_absent=True)
            return {
                "articles": len(articles),
                "source": "SEC official RSS",
                "sentiment": "not calculated",
            }
        finally:
            await news.aclose()
    filters = {"id": {"$in": payload["asset_ids"]}} if payload.get("asset_ids") else {}
    securities: list[AssetDefinition] = [
        AssetDefinition.model_validate(value)
        for value in await store.find("assets", filters, limit=100)
    ]
    if payload.get("asset_id"):
        securities = [asset for asset in securities if asset.id == payload["asset_id"]]
    output: dict[str, Any] = {
        "processed": 0,
        "failures": [],
        "skipped": [],
        "coverage_limit": "At most one hundred securities per job; provide asset_ids "
        "for explicit batches.",
    }
    if kind == "prices":
        api_key = config.coingecko_api_key.get_secret_value() if config.coingecko_api_key else None
        provider = MarketDataService(mode=config.market_data_mode, coingecko_api_key=api_key)
        repository = MarketRepository(provider, config.cache_ttl_seconds)
        lake = ParquetLake(config.parquet_directory)
        try:
            for asset in securities:
                previous = await latest_snapshot(store, asset.id, config.market_data_mode)
                period: Period = (
                    "1mo"
                    if previous and datetime.now(UTC) - previous.quote.as_of < timedelta(days=29)
                    else "1y"
                )
                try:
                    snapshot, _ = await repository.snapshot(
                        store, asset, period, config.market_data_mode
                    )
                    lease = f"lake:{asset.id}:{snapshot.quote.source}:{snapshot.mode}"
                    owner = uuid4().hex
                    if await store.acquire_lease(lease, owner, 60):
                        try:
                            await asyncio.to_thread(lake.upsert, asset.id, snapshot)
                        finally:
                            await store.release_lease(lease, owner)
                    output["processed"] += 1
                except ProviderError:
                    output["failures"].append(
                        {"asset_id": asset.id, "error": "provider unavailable"}
                    )
            output["incremental_policy"] = (
                "Recent listings refresh a rolling month with overlap and "
                "deduplicated writes; gaps backfill a year."
            )
            return output
        finally:
            await provider.aclose()
    if kind == "fundamentals":
        provider_sec = SECProvider(config.sec_user_agent)
        try:
            for asset in securities:
                if not asset.cik or not config.sec_user_agent:
                    output["skipped"].append(
                        {"asset_id": asset.id, "reason": "SEC contact or verified CIK unavailable"}
                    )
                    continue
                try:
                    fundamentals = await provider_sec.fundamentals(asset)
                    if fundamentals.get("reporting_period") is None:
                        output["skipped"].append(
                            {"asset_id": asset.id, "reason": "No comparable annual statements"}
                        )
                        continue
                    identifier = f"{asset.id}:{fundamentals['reporting_period']}:sec"
                    await store.put(
                        "financial_statements", identifier, {**fundamentals, "asset_id": asset.id}
                    )
                    output["processed"] += 1
                except ProviderError:
                    output["failures"].append(
                        {"asset_id": asset.id, "error": "SEC provider unavailable"}
                    )
            return output
        finally:
            await provider_sec.aclose()
    if kind not in {"indicators", "screening"}:
        raise ValueError("Unknown workflow")
    strategies = [payload["strategy"]] if payload.get("strategy") else list(STRATEGIES)
    for definition in strategy_catalog():
        await store.put("screening_strategies", definition["id"], definition)
    for asset in securities:
        analysis_snapshot = await latest_snapshot(store, asset.id, config.market_data_mode)
        if kind == "indicators":
            if analysis_snapshot:
                await store.put(
                    "market_data_metadata",
                    f"indicators:{asset.id}:{config.market_data_mode}",
                    {
                        "asset_id": asset.id,
                        "mode": config.market_data_mode,
                        "source": analysis_snapshot.quote.source,
                        "as_of": analysis_snapshot.quote.as_of,
                        "indicators": summarize_prices(
                            analysis_snapshot.history, 365 if asset.asset_type == "crypto" else 252
                        ),
                    },
                )
                output["processed"] += 1
            continue
        statements = await store.find(
            "financial_statements", {"asset_id": asset.id}, sort=[("available_at", -1)], limit=1
        )
        rate = (
            await fx_at(store, analysis_snapshot.quote.currency, datetime.now(UTC))
            if analysis_snapshot
            else None
        )
        for strategy in strategies:
            result = evaluate(
                asset,
                analysis_snapshot,
                statements[0] if statements else None,
                strategy,
                fx_to_gbp=rate,
            )
            result.update(mode=config.market_data_mode, asset=asset.model_dump())
            await store.put(
                "screening_results", f"{config.market_data_mode}:{strategy}:{asset.id}", result
            )
            await record_history(store, result)
            output["processed"] += 1
    return output
