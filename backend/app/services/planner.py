from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

from backend.app.database.store import Store
from backend.app.repositories.bootstrap import DEFAULT_LIMITS
from backend.app.services.portfolio import cents, portfolio_summary


async def build_plan(store: Store, portfolio_id: str | None = None) -> dict[str, Any]:
    settings = await store.get("allocation_preferences", 1)
    assert settings is not None
    budget = settings["monthly_budget_gbp"]
    limits = {**DEFAULT_LIMITS, **settings.get("risk_limits", {})}
    context = await portfolio_summary(store, portfolio_id) if portfolio_id else None
    suggestions: list[dict[str, Any]] = []
    estimated_fees = Decimal(0)
    remaining = budget
    now = datetime.now(UTC)
    limitations = [
        "Research proposal only; user approval is required. No trade is executed.",
        "Budget is a planned new contribution; it is not counted as cash already deposited.",
        "Unknown broker access, liquidity, sector evidence or valuation prevents purchases.",
    ]
    if context and context["total_value_gbp"] is None:
        limitations.append(
            "Portfolio marks or FX are missing; the entire contribution remains cash."
        )
    elif context is not None:
        total = context["total_value_gbp"] + budget
        holding_assets = {
            item["asset_id"]: await store.get("assets", item["asset_id"])
            for item in context["holdings"]
        }
        sector_spend: dict[str, Decimal] = {}
        existing = {item["asset_id"]: item["market_value_gbp"] for item in context["holdings"]}
        for category, strategy in (
            ("wealth_builder", "wealth_builder"),
            ("growth", "growth"),
            ("multibagger", "turnaround"),
            ("crypto", "crypto"),
        ):
            target = budget * Decimal(str(settings["allocation"][category])) / 100
            underweight = max(
                Decimal(0),
                total * Decimal(str(settings["allocation"][category])) / 100
                - context["allocation"].get(category, Decimal(0)),
            )
            amount = min(target, underweight, remaining)
            candidates = await store.find(
                "screening_results",
                {"strategy": strategy, "status": "eligible", "mode": "live"},
                sort=[("opportunity_score", -1)],
                limit=100,
            )
            for candidate in candidates:
                if (
                    candidate.get("risk_score") is None
                    or candidate["risk_score"] > limits["maximum_risk_score"]
                ):
                    continue
                if candidate.get("opportunity_score", 0) < limits["minimum_opportunity_score"]:
                    continue
                asset = await store.get("assets", candidate["asset_id"])
                evidence = candidate.get("verified_constraints", {})
                # An eligibility score alone cannot establish an executable investment.
                if (
                    not asset
                    or asset.get("broker_accessible") is not True
                    or not asset.get("sector")
                ):
                    continue
                if not evidence.get("liquidity_sufficient") or not evidence.get(
                    "valuation_reviewed"
                ):
                    continue
                available = candidate.get("as_of")
                if isinstance(available, str):
                    available = datetime.fromisoformat(available)
                if not available or (now - available).total_seconds() > 86400:
                    continue
                fee = Decimal(str(limits["estimated_trade_fee_gbp"]))
                maximum = max(
                    Decimal(0),
                    total * Decimal(str(limits["maximum_position_pct"])) / 100
                    - existing.get(asset["id"], Decimal(0)),
                )
                proposed = cents(min(amount, maximum))
                if category == "multibagger":
                    maximum_spec = max(
                        Decimal(0),
                        total * Decimal(str(limits["maximum_speculative_pct"])) / 100
                        - context["allocation"].get("multibagger", Decimal(0)),
                    )
                    proposed = min(proposed, cents(maximum_spec))
                sector_current = sum(
                    (
                        item["market_value_gbp"]
                        for item in context["holdings"]
                        if (holding_assets.get(item["asset_id"]) or {}).get("sector")
                        == asset["sector"]
                    ),
                    Decimal(0),
                )
                sector_capacity = max(
                    Decimal(0),
                    total * Decimal(str(limits["maximum_sector_pct"])) / 100
                    - sector_current
                    - sector_spend.get(asset["sector"], Decimal(0)),
                )
                reserve = cents(
                    max(
                        budget * Decimal(str(settings["allocation"]["cash"])) / 100,
                        total * Decimal(str(limits["minimum_cash_pct"])) / 100
                        - context["cash_gbp"],
                    )
                )
                proposed = cents(
                    min(proposed, sector_capacity, max(Decimal(0), remaining - reserve - fee))
                )
                if proposed <= fee:
                    continue
                suggestions.append(
                    {
                        "asset_id": asset["id"],
                        "ticker": asset["ticker"],
                        "category": category,
                        "amount_gbp": proposed,
                        "rationale": "Underweight category with sufficient verified screening and "
                        "execution constraints.",
                        "risks": candidate["risks"],
                        "sources": candidate["sources"],
                        "data_timestamp": available,
                    }
                )
                remaining -= proposed + fee
                estimated_fees += fee
                sector_spend[asset["sector"]] = (
                    sector_spend.get(asset["sector"], Decimal(0)) + proposed
                )
                existing[asset["id"]] = existing.get(asset["id"], Decimal(0)) + proposed
                break
    if not suggestions:
        limitations.append(
            "No candidate satisfies all evidence and portfolio "
            "constraints. Holding cash is an intentional outcome."
        )
    suggestions.append(
        {
            "asset_id": None,
            "ticker": None,
            "category": "cash",
            "amount_gbp": cents(remaining),
            "rationale": "Cash reserve and unallocated contribution retained until "
            "suitable evidence is available.",
            "risks": ["Cash has inflation and opportunity-cost risks."],
            "sources": [],
            "data_timestamp": now,
        }
    )
    plan = {
        "id": uuid4().hex,
        "portfolio_id": portfolio_id,
        "created_at": now,
        "budget_gbp": budget,
        "suggestions": suggestions,
        "cash_gbp": cents(remaining),
        "estimated_fees_gbp": estimated_fees,
        "requires_approval": True,
        "limitations": limitations,
    }
    await store.put("investment_recommendations", plan["id"], plan)
    return plan
