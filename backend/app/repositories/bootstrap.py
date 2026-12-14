from datetime import UTC, date, datetime
from decimal import Decimal

from backend.app.database.store import Store
from backend.app.integrations.catalog import CATALOG
from backend.app.schemas.planning import DEFAULT_ALLOCATION

DEFAULT_LIMITS = {
    "maximum_position_pct": 10.0,
    "maximum_sector_pct": 35.0,
    "maximum_speculative_pct": 10.0,
    "minimum_cash_pct": 5.0,
    "minimum_opportunity_score": 70.0,
    "maximum_risk_score": 50.0,
    "estimated_trade_fee_gbp": Decimal("1.00"),
}


async def bootstrap(store: Store, owner_password_hash: str = "") -> None:
    """Seed reference identifiers and owner preferences, never observations."""
    now = datetime.now(UTC)
    for definition in CATALOG:
        current = await store.get("assets", definition.id)
        values = definition.model_dump()
        if current is not None:
            values.update(current)
        await store.put("assets", definition.id, values)
        await store.put(
            "exchanges",
            definition.exchange,
            {
                "name": definition.exchange,
                "mic": definition.mic,
                "source": "configured catalog",
            },
            if_absent=True,
        )
        for provider in definition.available_providers:
            identifier = definition.ticker if provider == "yahoo" else definition.id
            key = f"{provider}:{definition.exchange}:{identifier}"
            await store.put(
                "asset_identifiers",
                key,
                {
                    "asset_id": definition.id,
                    "provider": provider,
                    "identifier": identifier,
                    "exchange": definition.exchange,
                },
                if_absent=True,
            )
    preferences = await store.get("allocation_preferences", 1)
    if preferences is None:
        await store.put(
            "allocation_preferences",
            1,
            {
                "monthly_budget_gbp": Decimal("400.00"),
                "allocation": DEFAULT_ALLOCATION.copy(),
                "risk_limits": DEFAULT_LIMITS.copy(),
                "updated_at": now,
            },
            if_absent=True,
        )
        for goal_key, amount, year in ((1, "10000", 2028), (2, "100000", 2031)):
            await store.put(
                "financial_goals",
                goal_key,
                {
                    "name": "First £10,000" if goal_key == 1 else "Towards £100,000",
                    "target_gbp": Decimal(amount),
                    "target_date": date(year, 12, 31),
                    "current_value_gbp": Decimal("0"),
                    "annual_return": Decimal("0.05"),
                },
                if_absent=True,
            )
    elif "risk_limits" not in preferences:
        preferences["risk_limits"] = DEFAULT_LIMITS.copy()
        await store.put("allocation_preferences", 1, preferences)
    await store.put(
        "users",
        "owner",
        {
            "username": "owner",
            "name": "Owner",
            "password_hash": owner_password_hash,
            "active": True,
            "updated_at": now,
        },
    )
    await store.put(
        "portfolios",
        "personal",
        {
            "name": "My portfolio",
            "currency": "GBP",
            "owner_id": "owner",
            "revision": 0,
            "created_at": now,
        },
        if_absent=True,
    )
