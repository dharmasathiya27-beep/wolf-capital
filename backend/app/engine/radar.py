"""Continuous Opportunity Radar and holding-risk monitoring.

Compares each live screening result with the previous day's recorded result, tests
whether newly admissible candidates would genuinely change the next plan (by running
the allocator, including the incumbent switching hysteresis), and writes deduplicated
alerts. One alert per kind, security and ISO week; thresholds are owner-configurable.
"""

import hashlib
import math
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from backend.app.database.store import Store
from backend.app.engine.allocator import allocate
from backend.app.engine.candidates import build_candidates, limits_from
from backend.app.engine.eligibility import BrokerProfile, Restrictions
from backend.app.engine.plans import load_holdings
from backend.app.engine.scoring import number
from backend.app.engine.thesis import STRATEGY_NAMES, assess_thesis
from backend.app.schemas.planning import RiskLimits
from backend.app.services.market import latest_snapshot

SEVERITY = {"info": 0, "low": 1, "medium": 2, "high": 3}
HISTORY_FIELDS = (
    "status",
    "opportunity_score",
    "risk_score",
    "data_quality_score",
    "metrics",
    "strategy_version",
    "as_of",
)


class AlertSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    minimum_severity: str = Field(default="low", pattern="^(info|low|medium|high)$")
    score_change_points: float = Field(default=10, ge=1, le=100)
    risk_change_points: float = Field(default=20, ge=1, le=100)
    valuation_change_pct: float = Field(default=25, ge=1, le=500)
    maximum_alerts_per_run: int = Field(default=20, ge=1, le=200)


async def record_history(store: Store, result: dict[str, Any]) -> None:
    """Append one compact screening observation per strategy, asset and day."""
    day = str(result["as_of"])[:10]
    key = f"{result['mode']}:{result['strategy']}:{result['asset_id']}:{day}"
    await store.put(
        "screening_history",
        key,
        {
            "mode": result["mode"],
            "strategy": result["strategy"],
            "asset_id": result["asset_id"],
            "day": day,
            **{name: result.get(name) for name in HISTORY_FIELDS},
        },
    )


async def previous_result(
    store: Store, strategy: str, asset_id: str, before_day: str
) -> dict[str, Any] | None:
    rows = await store.find(
        "screening_history",
        {"mode": "live", "strategy": strategy, "asset_id": asset_id, "day": {"$lt": before_day}},
        sort=[("day", -1)],
        limit=1,
    )
    return rows[0] if rows else None


def range_text(metrics: dict[str, Any]) -> str:
    volatility = number(metrics.get("annualized_volatility_20"))
    drawdown = number(metrics.get("max_drawdown"))
    parts = []
    if volatility is not None:
        parts.append(
            "observed volatility implies a one-standard-deviation one-year range of roughly "
            f"{(math.exp(-volatility) - 1) * 100:.0f}% to +{(math.exp(volatility) - 1) * 100:.0f}%"
        )
    if drawdown is not None:
        parts.append(f"worst observed drawdown {drawdown * 100:.0f}%")
    if not parts:
        return "Upside and downside cannot be quantified from available evidence."
    return "Not a forecast: " + "; ".join(parts) + "."


async def run_radar(store: Store, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    today = now.date().isoformat()
    week = "{}-W{:02d}".format(*now.isocalendar()[:2])
    preferences = await store.get("allocation_preferences", 1)
    if preferences is None:
        raise ValueError("Preferences are not initialised")
    settings = AlertSettings.model_validate(preferences.get("alert_settings", {}))
    risk = RiskLimits.model_validate(preferences.get("risk_limits", {}))
    broker = BrokerProfile.model_validate(preferences.get("broker", {}))
    restrictions = Restrictions.model_validate(preferences.get("restrictions", {}))
    limits = limits_from(risk, broker)
    pool = await build_candidates(store, risk, broker, restrictions, now)
    holdings, cash, _, _ = await load_holdings(store, "personal", pool)
    held = {holding.asset_id: holding for holding in holdings}
    budget: Decimal = preferences["monthly_budget_gbp"]
    next_plan = allocate(holdings, cash, budget, preferences["allocation"], pool.candidates, limits)
    funded = {order.asset_id for order in next_plan.orders}
    admitted = {candidate.asset_id: candidate for candidate in pool.candidates}
    rejected = {row["asset_id"]: row["reason"] for row in pool.rejections}
    alerts: list[dict[str, Any]] = []

    def alert(kind: str, severity: str, asset: dict[str, Any], **fields: Any) -> None:
        alerts.append(
            {
                "kind": kind,
                "severity": severity,
                "asset_id": asset.get("id"),
                "ticker": asset.get("ticker"),
                "name": asset.get("name"),
                "created_at": now,
                "status": "open",
                "urgent": severity == "high",
                "dedupe_key": f"{kind}:{asset.get('id')}:{week}",
                **fields,
            }
        )

    for asset_id, results in pool.results_by_asset.items():
        asset = pool.assets.get(asset_id) or await store.get("assets", asset_id) or {"id": asset_id}
        for result in results:
            previous = await previous_result(store, result["strategy"], asset_id, today)
            strategy = STRATEGY_NAMES.get(result["strategy"], result["strategy"])
            evidence = [
                {"source": source.get("source"), "as_of": source.get("as_of")}
                for source in result.get("sources", [])
            ]
            metrics = result.get("metrics") or {}
            newly_eligible = result["status"] == "eligible" and (
                previous is None or previous.get("status") != "eligible"
            )
            if newly_eligible and asset_id not in held:
                is_funded = asset_id in funded
                candidate = admitted.get(asset_id)
                await store.put(
                    "research_candidates",
                    asset_id,
                    {
                        "asset_id": asset_id,
                        "ticker": asset.get("ticker"),
                        "strategy": result["strategy"],
                        "detected_at": now,
                        "opportunity_score": result.get("opportunity_score"),
                        "risk_score": result.get("risk_score"),
                        "admissible": candidate is not None,
                        "rejection_reason": rejected.get(asset_id),
                        "would_be_funded_next_plan": is_funded,
                        "composite_score": round(candidate.composite(), 2) if candidate else None,
                        "status": "new",
                    },
                )
                if candidate is None:
                    continue  # Screen-only pass: recorded as a candidate, no alert noise.
                same = [h for h in holdings if h.category == candidate.category]
                incumbent_note = (
                    "It ranks above existing holdings in its category by more than the "
                    "switching threshold."
                    if is_funded and same
                    else "Existing holdings in its category keep priority (switching "
                    "threshold, limits or category budget)."
                    if same
                    else "No current holding in this category."
                )
                alert(
                    "new_opportunity",
                    "medium" if is_funded else "low",
                    asset,
                    what_changed=f"Newly eligible under {strategy} "
                    f"(opportunity {result.get('opportunity_score')}, "
                    f"risk {result.get('risk_score')}).",
                    why_it_matters="Admissible after every evidence, liquidity, freshness and "
                    "eligibility gate. " + incumbent_note,
                    evidence=evidence,
                    upside_downside=range_text(metrics),
                    next_step="Review the evidence; it is included in the next monthly plan."
                    if is_funded
                    else "Monitor; it would not receive money in the next plan as things stand.",
                    consider_for_next_contribution=is_funded,
                )
            elif (
                previous is not None
                and result["status"] == "eligible"
                and asset_id not in held
                and (number(result.get("opportunity_score")) or 0)
                - (number(previous.get("opportunity_score")) or 0)
                >= settings.score_change_points
            ):
                alert(
                    "score_improvement",
                    "low",
                    asset,
                    what_changed=f"{strategy} opportunity score rose from "
                    f"{previous.get('opportunity_score')} to {result.get('opportunity_score')}.",
                    why_it_matters="Improving evidence may change future rankings.",
                    evidence=evidence,
                    upside_downside=range_text(metrics),
                    next_step="Monitor.",
                    consider_for_next_contribution=asset_id in funded,
                )
            if asset_id in held and previous is not None:
                risk_now = number(result.get("risk_score"))
                risk_before = number(previous.get("risk_score"))
                if (
                    risk_now is not None
                    and risk_before is not None
                    and risk_now - risk_before >= settings.risk_change_points
                ):
                    alert(
                        "risk_increase",
                        "medium",
                        asset,
                        what_changed=f"{strategy} risk checklist rose from {risk_before} "
                        f"to {risk_now}.",
                        why_it_matters="A held position shows more flagged risk checks.",
                        evidence=evidence,
                        upside_downside=range_text(metrics),
                        next_step="Review the thesis before adding money.",
                        consider_for_next_contribution=False,
                    )
            pe_now = number(metrics.get("pe_ratio"))
            pe_before = number((previous or {}).get("metrics", {}).get("pe_ratio"))
            if (
                pe_now
                and pe_before
                and pe_before > 0
                and abs(pe_now / pe_before - 1) * 100 >= settings.valuation_change_pct
                and (asset_id in held or asset_id in admitted)
            ):
                alert(
                    "valuation_change",
                    "info",
                    asset,
                    what_changed=f"Trailing P/E moved from {pe_before:.1f} to {pe_now:.1f}.",
                    why_it_matters="A material valuation move can change attractiveness.",
                    evidence=evidence,
                    upside_downside=range_text(metrics),
                    next_step="Review valuation evidence.",
                    consider_for_next_contribution=asset_id in funded,
                )
    for holding in holdings:
        asset = pool.assets.get(holding.asset_id) or {"id": holding.asset_id}
        results = pool.results_by_asset.get(holding.asset_id, [])
        status, reasons = assess_thesis(asset, results)
        if status in {"deteriorating", "broken"}:
            metrics = next((r.get("metrics") or {} for r in results), {})
            alert(
                "thesis_deterioration",
                "high" if status == "broken" else "medium",
                asset,
                what_changed=f"Thesis assessed as {status}: " + " ".join(reasons),
                why_it_matters="Material deterioration can lead to permanent capital loss.",
                evidence=[
                    {"source": s.get("source"), "as_of": s.get("as_of")}
                    for r in results
                    for s in r.get("sources", [])
                ][:6],
                upside_downside=range_text(metrics),
                next_step="Review now; the next plan proposes "
                + ("an exit." if status == "broken" else "a reduction and no new money."),
                consider_for_next_contribution=False,
            )
        snapshot = await latest_snapshot(store, holding.asset_id, "live")
        if snapshot is None or (now - snapshot.quote.as_of).total_seconds() > (
            risk.maximum_price_age_hours * 3600
        ):
            alert(
                "stale_data",
                "low",
                asset,
                what_changed="No fresh live price is stored for this holding.",
                why_it_matters="Valuation, weights and risk checks rely on current data.",
                evidence=[],
                upside_downside="Cannot be assessed without current data.",
                next_step="Run a price refresh; check provider health.",
                consider_for_next_contribution=False,
            )
    threshold = SEVERITY[settings.minimum_severity]
    selected = sorted(
        (a for a in alerts if SEVERITY[a["severity"]] >= threshold),
        key=lambda a: (-SEVERITY[a["severity"]], a["dedupe_key"]),
    )[: settings.maximum_alerts_per_run]
    created = 0
    for value in selected:
        key = hashlib.sha256(value["dedupe_key"].encode()).hexdigest()[:32]
        created += int(await store.put("alerts", key, value, if_absent=True))
    return {
        "evaluated_results": sum(len(v) for v in pool.results_by_asset.values()),
        "admissible_candidates": len(pool.candidates),
        "alerts_detected": len(alerts),
        "alerts_created": created,
        "alerts_suppressed_as_duplicates": len(selected) - created,
        "alerts_below_threshold_or_cap": len(alerts) - len(selected),
    }
