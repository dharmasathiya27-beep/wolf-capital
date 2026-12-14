"""Monthly investment plans: initial construction, dynamic re-optimisation and decisions.

A plan is an immutable, versioned research proposal. Owner decisions are stored as
separate records; approving a recommendation never records a transaction or changes
holdings. Every actionable or watch recommendation is written to the decision journal.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from backend.app.analytics.goals import project_goal
from backend.app.database.store import Store
from backend.app.engine.allocator import (
    INVESTED_CATEGORIES,
    ZERO,
    Allocation,
    Candidate,
    Holding,
    Limits,
    Order,
    allocate,
    fx_cost_for,
)
from backend.app.engine.candidates import CandidateSet, build_candidates, limits_from
from backend.app.engine.constraints import validate_allocation
from backend.app.engine.eligibility import BrokerProfile, Restrictions
from backend.app.engine.thesis import CATEGORY_TIER, STRATEGY_NAMES, assess_thesis
from backend.app.schemas.domain import GoalRecord
from backend.app.schemas.planning import RiskLimits
from backend.app.services.portfolio import portfolio_summary

Trigger = Literal["manual", "monthly", "budget_change", "radar", "initial"]
DECIDABLE = {"BUY", "ACCUMULATE", "REDUCE", "EXIT"}
JOURNALED = DECIDABLE | {"WATCH"}
SCENARIOS = ("equal_scores", "double_risk_penalty")
CATEGORY_RISKS = {
    "wealth_builder": "Equity market risk: even broad funds can fall by a third or more in "
    "severe bear markets; fund overlap with other holdings is not yet measured.",
    "growth": "Single-company risk: disappointing results or valuation de-rating can cause "
    "large price falls.",
    "multibagger": "Higher-risk research category: permanent loss of capital is possible.",
    "crypto": "Extreme volatility, no cash flows to anchor value, and regulatory and custody risk.",
}


def pct(part: Decimal, whole: Decimal) -> float | None:
    return round(float(part / whole * 100), 2) if whole > 0 else None


async def load_holdings(
    store: Store, portfolio_id: str | None, candidates: CandidateSet
) -> tuple[list[Holding], Decimal, dict[str, Any] | None, list[str]]:
    if not portfolio_id or await store.get("portfolios", portfolio_id) is None:
        return [], ZERO, None, []
    summary = await portfolio_summary(store, portfolio_id)
    notes = []
    holdings = []
    for item in summary["holdings"]:
        asset = await store.get("assets", item["asset_id"]) or {"id": item["asset_id"]}
        candidates.assets.setdefault(item["asset_id"], asset)
        results = candidates.results_by_asset.get(item["asset_id"], [])
        status, reasons = assess_thesis(asset, results)
        value = item["market_value_gbp"]
        if value is None:
            value = item["cost_basis_gbp"]
            notes.append(
                f"{item['ticker']} has no current valuation; cost basis is used for weights."
            )
        best = max(results, key=lambda r: r.get("opportunity_score") or 0, default=None)
        category = item.get("category") or "growth"
        holdings.append(
            Holding(
                asset_id=item["asset_id"],
                ticker=item["ticker"],
                category=category,
                risk_tier=(best or {}).get("risk_tier") or CATEGORY_TIER.get(category, "growth"),
                sector=asset.get("sector")
                or {"etf": "Diversified fund", "crypto": "Digital assets"}.get(
                    asset.get("asset_type", ""), "Unclassified"
                ),
                value_gbp=value,
                thesis=status,
                thesis_reasons=tuple(reasons),
            )
        )
    return holdings, summary["cash_gbp"], summary, notes


def selection_frequency(
    holdings: list[Holding],
    cash: Decimal,
    contribution: Decimal,
    targets: dict[str, float],
    pool: list[Candidate],
    limits: Limits,
) -> dict[str, int]:
    """How many alternative scoring scenarios also select each asset."""
    counts: dict[str, int] = {}
    for mode in SCENARIOS:
        result = allocate(holdings, cash, contribution, targets, pool, limits, mode)  # type: ignore[arg-type]
        for order in result.orders:
            counts[order.asset_id] = counts.get(order.asset_id, 0) + 1
    return counts


def goal_impacts(goals: list[dict[str, Any]], budget: Decimal) -> list[dict[str, Any]]:
    today = datetime.now(ZoneInfo("Europe/London")).date()
    impacts = []
    for goal in goals:
        projection = project_goal(GoalRecord.model_validate(goal), budget, today)
        impacts.append(
            {
                "goal_id": projection.id,
                "name": projection.name,
                "target_gbp": projection.target_gbp,
                "target_date": projection.target_date,
                "monthly_contribution_gbp": budget,
                "projected_value_gbp": projection.projected_value_gbp,
                "shortfall_gbp": projection.shortfall_gbp,
                "required_monthly_gbp": projection.required_monthly_gbp,
                "assumed_annual_return": projection.annual_return,
                "on_track": projection.shortfall_gbp == 0,
            }
        )
    return impacts


def explain_changes(previous: dict[str, Any] | None, plan: dict[str, Any]) -> list[str]:
    if previous is None:
        return ["First plan: no previous proposal to compare."]
    notes = []
    if previous["budget_gbp"] != plan["budget_gbp"]:
        notes.append(
            f"Monthly contribution changed from £{previous['budget_gbp']} to "
            f"£{plan['budget_gbp']}; the allocation was recalculated from current holdings, "
            "category gaps, limits and candidates rather than scaled."
        )
    before = {
        item["asset_id"]: item
        for item in previous["items"]
        if item["action"] in {"BUY", "ACCUMULATE"}
    }
    after = {
        item["asset_id"]: item for item in plan["items"] if item["action"] in {"BUY", "ACCUMULATE"}
    }
    for asset_id, item in after.items():
        old = before.get(asset_id)
        if old is None:
            notes.append(f"{item['ticker']} added (£{item['amount_gbp']}): {item['selection']}")
        elif old["amount_gbp"] != item["amount_gbp"]:
            direction = "increased" if item["amount_gbp"] > old["amount_gbp"] else "reduced"
            notes.append(
                f"{item['ticker']} {direction} from £{old['amount_gbp']} to "
                f"£{item['amount_gbp']} (category budget £{item['category_budget_gbp']}, "
                f"position capacity changes with total value)."
            )
    for asset_id, old in before.items():
        if asset_id not in after:
            current = next((i for i in plan["items"] if i.get("asset_id") == asset_id), None)
            reason = (
                current.get("selection") or current.get("why_not_selected")
                if current
                else "no longer an admissible candidate"
            )
            notes.append(f"{old['ticker']} no longer receives new money: {reason}")
    if previous["cash_retained_gbp"] != plan["cash_retained_gbp"]:
        notes.append(
            f"Retained cash moved from £{previous['cash_retained_gbp']} to "
            f"£{plan['cash_retained_gbp']}."
        )
    return notes or ["No material change from the previous plan."]


async def build_plan(
    store: Store,
    *,
    portfolio_id: str | None = "personal",
    trigger: Trigger = "manual",
    contribution_deposited: bool = False,
    job_id: str | None = None,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    preferences = await store.get("allocation_preferences", 1)
    if preferences is None:
        raise ValueError("Preferences are not initialised")
    risk = RiskLimits.model_validate(preferences.get("risk_limits", {}))
    broker = BrokerProfile.model_validate(preferences.get("broker", {}))
    restrictions = Restrictions.model_validate(preferences.get("restrictions", {}))
    budget: Decimal = preferences["monthly_budget_gbp"]
    targets: dict[str, float] = preferences["allocation"]
    limits = limits_from(risk, broker)
    pool = await build_candidates(store, risk, broker, restrictions, now)
    holdings, ledger_cash, summary, notes = await load_holdings(store, portfolio_id, pool)
    # If this month's contribution is already deposited, it is part of ledger cash.
    contribution = ZERO if contribution_deposited else budget
    allocation = allocate(holdings, ledger_cash, contribution, targets, pool.candidates, limits)
    violations = validate_allocation(
        holdings, ledger_cash, contribution, allocation, pool.candidates, limits
    )
    limitations = [
        "Research proposal requiring your approval. Nothing is executed and approving "
        "does not record a transaction.",
        "Scores are disclosed heuristic checklists, not probabilities or return forecasts.",
        "Broker availability is unverified unless an instrument list has been imported.",
        *notes,
    ]
    if broker.supports_fractional:
        limitations.append(
            "Sizing assumes fractional shares; disable this in settings if your broker "
            "does not offer them."
        )
    if violations:
        # Fail safe: never publish a proposal that breaches the owner's limits.
        limitations.append("Allocation failed independent validation; all money retained.")
        allocation = allocate(holdings, ledger_cash, contribution, targets, [], limits)
    frequency = selection_frequency(
        holdings, ledger_cash, contribution, targets, pool.candidates, limits
    )
    total = allocation.total_value_gbp
    by_id = {candidate.asset_id: candidate for candidate in pool.candidates}
    position_before = {holding.asset_id: holding.value_gbp for holding in holdings}
    ordered = {order.asset_id for order in allocation.orders}
    sold = {sale.asset_id for sale in allocation.sales}
    plan_id = uuid4().hex
    items: list[dict[str, Any]] = []

    def alternatives(category: str, exclude: str) -> list[dict[str, Any]]:
        rows = []
        for candidate in sorted(
            (c for c in pool.candidates if c.category == category and c.asset_id != exclude),
            key=lambda c: -c.composite(),
        )[:3]:
            rows.append(
                {
                    "asset_id": candidate.asset_id,
                    "ticker": candidate.ticker,
                    "composite_score": round(candidate.composite(), 2),
                    "selected": candidate.asset_id in ordered,
                    "why_not_preferred": "Also selected in this plan."
                    if candidate.asset_id in ordered
                    else allocation.skipped.get(candidate.asset_id, "Lower composite score."),
                }
            )
        return rows

    def base_item(asset_id: str, action: str) -> dict[str, Any]:
        detail = pool.details.get(asset_id, {})
        asset = detail.get("asset") or pool.assets.get(asset_id) or {}
        result = detail.get("result", {})
        return {
            "id": f"{plan_id}-{len(items)}",
            "plan_id": plan_id,
            "action": action,
            "created_at": now,
            "asset_id": asset_id,
            "ticker": asset.get("ticker", asset_id),
            "name": asset.get("name"),
            "exchange": asset.get("exchange"),
            "mic": asset.get("mic"),
            "asset_type": asset.get("asset_type"),
            "sector": by_id[asset_id].sector if asset_id in by_id else asset.get("sector"),
            "strategy": result.get("strategy"),
            "strategy_name": STRATEGY_NAMES.get(result.get("strategy", ""), None),
            "strategy_version": result.get("strategy_version"),
            "price": detail.get("price"),
            "price_currency": detail.get("price_currency"),
            "price_as_of": detail.get("price_as_of"),
            "price_source": detail.get("price_source"),
            "fx_to_gbp": detail.get("fx_to_gbp"),
            "scores": {
                "opportunity": result.get("opportunity_score"),
                "financial_strength": result.get("financial_strength_score"),
                "growth": result.get("growth_score"),
                "valuation": result.get("valuation_score"),
                "risk": result.get("risk_score"),
                "data_quality": result.get("data_quality_score"),
                "composite": detail.get("composite"),
            },
            "thesis": detail.get("thesis"),
            "valuation_assessment": detail.get("valuation"),
            "risks": [
                *(
                    [CATEGORY_RISKS[result["category"]]]
                    if result.get("category") in CATEGORY_RISKS
                    else []
                ),
                *(
                    [
                        f"Currency risk: GBP returns depend on the {detail['price_currency']} "
                        "exchange rate."
                    ]
                    if detail.get("price_currency") not in {None, "GBP", "GBX"}
                    else []
                ),
                *result.get("risks", [])[:-1],
                *[
                    f"Risk check flagged: {flag.replace('_', ' ')}."
                    for flag in result.get("risk_flags", [])
                ],
            ],
            "evidence": [
                {
                    "metric": row["metric"],
                    "value": row["value"],
                    "passed": row["passed"],
                    "required": row.get("required"),
                }
                for row in result.get("evidence", [])
            ],
            "sources": result.get("sources", []),
            "screened_at": result.get("as_of"),
            "eligibility": detail.get("eligibility"),
            "liquidity_gbp": detail.get("liquidity_gbp"),
            "liquidity_basis": detail.get("liquidity_basis"),
            "confidence_limitations": [
                "Opportunity and risk scores are rule checklists; they are not calibrated.",
                *(
                    [f"Missing optional evidence: {', '.join(result['missing_fields'])}."]
                    if result.get("missing_fields")
                    else []
                ),
            ],
        }

    for order in allocation.orders:
        candidate = by_id[order.asset_id]
        before = position_before.get(order.asset_id, ZERO)
        item = base_item(order.asset_id, order.action)
        frequency_count = frequency.get(order.asset_id, 0)
        item.update(
            category=order.category,
            amount_gbp=order.amount_gbp,
            allocation_pct_of_contribution=pct(order.cash_used, allocation.available_gbp),
            estimated_costs={
                "dealing_fee_gbp": order.fee_gbp,
                "fx_conversion_gbp": order.fx_cost_gbp,
                "total_gbp": order.fee_gbp + order.fx_cost_gbp,
            },
            estimated_units=(
                str((order.amount_gbp / candidate.price_gbp).quantize(Decimal("0.0001")))
                if candidate.price_gbp
                else None
            ),
            category_budget_gbp=allocation.category_budgets[order.category],
            portfolio_impact={
                "weight_before_pct": pct(before, total),
                "weight_after_pct": pct(before + order.amount_gbp, total),
                "category_target_pct": targets.get(order.category),
                "category_before_pct": pct(allocation.category_current[order.category], total),
                "sector": candidate.sector,
            },
            stability=f"Selected in {frequency_count + 1} of {len(SCENARIOS) + 1} scoring "
            "scenarios (base, equal scores, doubled risk penalty).",
            selection="Highest-ranked admissible "
            f"{order.category.replace('_', ' ')} candidate within limits"
            + (" (existing holding with intact thesis)." if before > 0 else "."),
            alternatives=alternatives(order.category, order.asset_id),
        )
        items.append(item)
    for sale in allocation.sales:
        item = base_item(sale.asset_id, sale.action)
        holding = next(h for h in holdings if h.asset_id == sale.asset_id)
        item.update(
            category=sale.category,
            amount_gbp=sale.amount_gbp,
            thesis=item["thesis"] or f"Thesis status: {holding.thesis}.",
            risks=sale.reasons,
            selection="Proposed sale; proceeds are not reinvested in this plan.",
            portfolio_impact={
                "weight_before_pct": pct(holding.value_gbp, total),
                "weight_after_pct": pct(holding.value_gbp - sale.amount_gbp, total),
            },
            estimated_costs={"dealing_fee_gbp": limits.fixed_fee_gbp},
        )
        items.append(item)
    for holding in holdings:
        if holding.asset_id in ordered or holding.asset_id in sold:
            continue
        item = base_item(holding.asset_id, "HOLD")
        item.update(
            category=holding.category,
            amount_gbp=ZERO,
            thesis=item["thesis"] or f"Thesis status: {holding.thesis}.",
            thesis_status=holding.thesis,
            risks=list(holding.thesis_reasons) or item["risks"],
            selection="Maintain: no new money this month "
            + (
                "(category at or above target, or limits reached)."
                if holding.thesis in {"intact", "unknown"}
                else f"(thesis {holding.thesis}; under review)."
            ),
            portfolio_impact={"weight_before_pct": pct(holding.value_gbp, total)},
        )
        items.append(item)
    held = {holding.asset_id for holding in holdings}
    watch = sorted(
        (c for c in pool.candidates if c.asset_id not in ordered and c.asset_id not in held),
        key=lambda c: -c.composite(),
    )[:5]
    for candidate in watch:
        item = base_item(candidate.asset_id, "WATCH")
        item.update(
            category=candidate.category,
            amount_gbp=ZERO,
            why_not_selected=allocation.skipped.get(candidate.asset_id, "Lower composite score."),
            selection="Admissible candidate not funded this month.",
        )
        items.append(item)
    wait_reasons = [
        f"Cash reserve £{allocation.reserve_gbp} "
        f"({max(targets.get('cash', 0), risk.minimum_cash_pct)}% of total value)."
    ]
    for category, reasons in allocation.unplaced.items():
        wait_reasons.extend(f"{category.replace('_', ' ')}: {reason}" for reason in reasons)
    items.append(
        {
            "id": f"{plan_id}-{len(items)}",
            "plan_id": plan_id,
            "action": "WAIT",
            "created_at": now,
            "asset_id": None,
            "ticker": None,
            "category": "cash",
            "amount_gbp": allocation.cash_retained_gbp,
            "selection": "Retained as cash.",
            "risks": ["Cash carries inflation and opportunity-cost risk."],
            "reasons": wait_reasons,
        }
    )
    purchases = sum((o.amount_gbp for o in allocation.orders), ZERO)
    costs = sum((o.fee_gbp + o.fx_cost_gbp for o in allocation.orders), ZERO)
    previous = await store.find(
        "monthly_investment_plans",
        {"portfolio_id": portfolio_id},
        sort=[("created_at", -1)],
        limit=1,
    )
    plan: dict[str, Any] = {
        "id": plan_id,
        "version": await store.next_id("plan_versions"),
        "portfolio_id": portfolio_id,
        "created_at": now,
        "trigger": trigger,
        "job_id": job_id,
        "status": "proposed",
        "requires_approval": True,
        "kind": "initial" if not holdings else "rebalance",
        "budget_gbp": budget,
        "funding": {
            "new_contribution_gbp": contribution,
            "existing_cash_gbp": ledger_cash,
            "contribution_already_deposited": contribution_deposited,
            "available_gbp": allocation.available_gbp,
        },
        "total_value_gbp": total,
        "purchases_gbp": purchases,
        "estimated_costs_gbp": costs,
        "cash_retained_gbp": allocation.cash_retained_gbp,
        "reserve_gbp": allocation.reserve_gbp,
        "partial": bool(allocation.unplaced) or not allocation.orders,
        "items": items,
        "categories": [
            {
                "category": category,
                "target_pct": targets.get(category),
                "current_gbp": allocation.category_current[category],
                "budget_gbp": allocation.category_budgets[category],
                "planned_gbp": sum(
                    (o.amount_gbp for o in allocation.orders if o.category == category), ZERO
                ),
                "after_pct": pct(
                    allocation.category_current[category]
                    + sum(
                        (o.amount_gbp for o in allocation.orders if o.category == category), ZERO
                    ),
                    total,
                ),
            }
            for category in INVESTED_CATEGORIES
        ],
        "constraints": risk.model_dump(),
        "broker": broker.model_dump(),
        "validation": {"violations": violations, "passed": not violations},
        "universe": pool.stats,
        "rejections": pool.rejections[:50],
        "goal_impact": goal_impacts(await store.find("financial_goals", limit=20), budget),
        "limitations": limitations,
        "method": "Deterministic constrained allocation v1 (see docs/calculations.md).",
        # Inputs needed to re-validate owner modifications against the same limits.
        "validation_context": {
            "holdings": [h.__dict__ | {"thesis_reasons": list(h.thesis_reasons)} for h in holdings],
            "cash_gbp": ledger_cash,
            "contribution_gbp": contribution,
            "candidates": [c.__dict__ for c in pool.candidates if c.asset_id in ordered],
            "limits": limits.__dict__,
        },
    }
    plan["changes_from_previous"] = explain_changes(previous[0] if previous else None, plan)
    await store.put("monthly_investment_plans", plan_id, plan)
    for item in items:
        await store.put("investment_recommendations", item["id"], item)
        if item["action"] in JOURNALED and item.get("asset_id"):
            await store.put(
                "decision_journal",
                f"rec:{item['id']}",
                {
                    "kind": "recommendation",
                    "recommendation_id": item["id"],
                    "plan_id": plan_id,
                    "asset_id": item["asset_id"],
                    "ticker": item["ticker"],
                    "action": item["action"],
                    "created_at": now,
                    "strategy": item.get("strategy"),
                    "price_at_analysis": item.get("price"),
                    "price_currency": item.get("price_currency"),
                    "price_as_of": item.get("price_as_of"),
                    "opportunity_score": item.get("scores", {}).get("opportunity"),
                    "risk_score": item.get("scores", {}).get("risk"),
                    "thesis": item.get("thesis"),
                    "expected_catalysts": [
                        "No verified catalyst evidence; AI research may add hypotheses."
                    ],
                    "risks": item.get("risks", []),
                    "proposed_amount_gbp": item.get("amount_gbp"),
                    "evidence": item.get("evidence", []),
                    "sources": item.get("sources", []),
                    "decision": "pending",
                    "thesis_changes": [],
                },
                if_absent=True,
            )
    return plan


async def plan_with_decisions(store: Store, plan: dict[str, Any]) -> dict[str, Any]:
    decisions = await store.find("recommendation_decisions", {"plan_id": plan["id"]}, limit=1000)
    latest: dict[str, dict[str, Any]] = {}
    for decision in sorted(decisions, key=lambda d: d["decided_at"]):
        latest[decision["recommendation_id"]] = decision
    for item in plan["items"]:
        item["decision"] = latest.get(item["id"])
    plan.pop("validation_context", None)
    return plan


async def record_decision(
    store: Store,
    plan_id: str,
    item_id: str,
    decision: Literal["approve", "reject", "modify"],
    amount_gbp: Decimal | None,
    note: str,
) -> dict[str, Any]:
    plan = await store.get("monthly_investment_plans", plan_id)
    if plan is None:
        raise LookupError("Plan not found")
    item = next((value for value in plan["items"] if value["id"] == item_id), None)
    if item is None:
        raise LookupError("Recommendation not found")
    if item["action"] not in DECIDABLE:
        raise ValueError("Only BUY, ACCUMULATE, REDUCE and EXIT recommendations take decisions")
    if decision == "modify":
        if amount_gbp is None or amount_gbp < 0:
            raise ValueError("A modified amount of at least zero is required")
        if item["action"] in {"BUY", "ACCUMULATE"}:
            await _validate_modified_purchase(store, plan, item, amount_gbp)
        elif amount_gbp > item["amount_gbp"] * 2:
            raise ValueError("Modified sale exceeds the review bound; re-plan instead")
    elif amount_gbp is not None:
        raise ValueError("Only modifications carry an amount")
    record = {
        "id": uuid4().hex,
        "plan_id": plan_id,
        "recommendation_id": item_id,
        "asset_id": item.get("asset_id"),
        "decision": decision,
        "amount_gbp": amount_gbp
        if decision == "modify"
        else (item["amount_gbp"] if decision == "approve" else ZERO),
        "note": note,
        "decided_at": datetime.now(UTC),
        "executed": False,
        "limitation": "Decision recorded only. Execute with your broker, then record the "
        "actual transaction in the portfolio ledger.",
    }
    await store.put("recommendation_decisions", record["id"], record)
    journal = await store.get("decision_journal", f"rec:{item_id}")
    if journal is not None:
        journal.update(
            decision={"approve": "approved", "reject": "rejected", "modify": "modified"}[decision],
            decided_amount_gbp=record["amount_gbp"],
            decided_at=record["decided_at"],
        )
        await store.put("decision_journal", f"rec:{item_id}", journal)
    return record


async def _validate_modified_purchase(
    store: Store, plan: dict[str, Any], item: dict[str, Any], amount: Decimal
) -> None:
    context = plan["validation_context"]
    decisions = await store.find("recommendation_decisions", {"plan_id": plan["id"]}, limit=1000)
    latest = {d["recommendation_id"]: d for d in sorted(decisions, key=lambda d: d["decided_at"])}
    limits = Limits(**context["limits"])
    candidates = [Candidate(**value) for value in context["candidates"]]
    by_id = {c.asset_id: c for c in candidates}
    orders = []
    for value in plan["items"]:
        if value["action"] not in {"BUY", "ACCUMULATE"}:
            continue
        chosen = latest.get(value["id"])
        size = (
            amount
            if value["id"] == item["id"]
            else chosen["amount_gbp"]
            if chosen
            else value["amount_gbp"]
        )
        if size == 0:
            continue
        rate = by_id[value["asset_id"]].fx_fee_rate
        orders.append(
            Order(
                value["asset_id"],
                value["category"],
                value["action"],
                size,
                limits.fixed_fee_gbp,
                fx_cost_for(size, rate),
                0.0,
            )
        )
    holdings = [
        Holding(**{**h, "thesis_reasons": tuple(h["thesis_reasons"])}) for h in context["holdings"]
    ]
    available = context["cash_gbp"] + context["contribution_gbp"]
    spent = sum((o.cash_used for o in orders), ZERO)
    proposal = Allocation(
        total_value_gbp=plan["total_value_gbp"],
        available_gbp=available,
        reserve_gbp=plan["reserve_gbp"],
        orders=orders,
        sales=[],
        cash_retained_gbp=available - spent,
        category_budgets={},
        category_current={},
    )
    violations = validate_allocation(
        holdings, context["cash_gbp"], context["contribution_gbp"], proposal, candidates, limits
    )
    if violations:
        raise ValueError("Modification rejected: " + " ".join(violations))
