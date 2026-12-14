"""Build admissible allocation candidates from stored screening evidence.

Every security that passed a screen but is not admitted receives an explicit
rejection reason. Only live-mode evidence is considered: development fixtures can
never become investment recommendations.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from backend.app.database.store import Store
from backend.app.engine import eligibility
from backend.app.engine.allocator import Candidate, Limits
from backend.app.engine.scoring import number
from backend.app.engine.thesis import thesis_text, valuation_text
from backend.app.schemas.planning import RiskLimits
from backend.app.screeners import STRATEGY_VERSION
from backend.app.services.market import fx_at, latest_snapshot

CRYPTO_MARKET_CAP_LIQUIDITY_GBP = 10_000_000_000


def default_sector(asset: dict[str, Any]) -> str:
    if asset.get("sector"):
        return str(asset["sector"])
    return {"etf": "Diversified fund", "crypto": "Digital assets"}.get(
        asset.get("asset_type", ""), "Unclassified"
    )


def limits_from(risk: RiskLimits, broker: eligibility.BrokerProfile) -> Limits:
    return Limits(
        maximum_position_pct=Decimal(str(risk.maximum_position_pct)),
        maximum_fund_position_pct=Decimal(str(risk.maximum_fund_position_pct)),
        maximum_sector_pct=Decimal(str(risk.maximum_sector_pct)),
        maximum_speculative_pct=Decimal(str(risk.maximum_speculative_pct)),
        maximum_crypto_pct=Decimal(str(risk.maximum_crypto_pct)),
        minimum_cash_pct=Decimal(str(risk.minimum_cash_pct)),
        maximum_turnover_pct=Decimal(str(risk.maximum_turnover_pct)),
        maximum_positions_per_category=risk.maximum_positions_per_category,
        minimum_position_gbp=max(risk.minimum_position_gbp, broker.minimum_order_gbp),
        maximum_fee_pct=Decimal(str(risk.maximum_fee_pct)),
        fixed_fee_gbp=risk.estimated_trade_fee_gbp,
        switch_threshold=risk.switch_threshold,
    )


@dataclass
class CandidateSet:
    candidates: list[Candidate] = field(default_factory=list)
    details: dict[str, dict[str, Any]] = field(default_factory=dict)
    rejections: list[dict[str, Any]] = field(default_factory=list)
    results_by_asset: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    assets: dict[str, dict[str, Any]] = field(default_factory=dict)
    stats: dict[str, Any] = field(default_factory=dict)


def composite(result: dict[str, Any]) -> float:
    opportunity = number(result.get("opportunity_score")) or 0
    risk = number(result.get("risk_score")) or 0
    quality = number(result.get("data_quality_score")) or 0
    return opportunity * (1 - risk / 200) * quality / 100


async def build_candidates(
    store: Store,
    risk: RiskLimits,
    broker: eligibility.BrokerProfile,
    restrictions: eligibility.Restrictions,
    now: datetime | None = None,
) -> CandidateSet:
    now = now or datetime.now(UTC)
    output = CandidateSet()
    results = await store.find("screening_results", {"mode": "live"}, limit=100000)
    status_counts: dict[str, int] = {}
    for result in results:
        output.results_by_asset.setdefault(result["asset_id"], []).append(result)
        status_counts[result["status"]] = status_counts.get(result["status"], 0) + 1
    imported = await store.count("broker_instruments", {"broker_id": broker.broker_id}) > 0
    screened_assets = len(output.results_by_asset)

    def reject(asset: dict[str, Any], result: dict[str, Any], reason: str) -> None:
        output.rejections.append(
            {
                "asset_id": asset.get("id", result["asset_id"]),
                "ticker": asset.get("ticker"),
                "strategy": result["strategy"],
                "opportunity_score": result.get("opportunity_score"),
                "reason": reason,
            }
        )

    for asset_id, asset_results in output.results_by_asset.items():
        eligible = [r for r in asset_results if r["status"] == "eligible"]
        if not eligible:
            continue
        asset = await store.get("assets", asset_id)
        if asset is None:
            continue
        output.assets[asset_id] = asset
        best = max(eligible, key=lambda r: (composite(r), r["strategy"]))
        as_of = datetime.fromisoformat(str(best["as_of"]).replace("Z", "+00:00"))
        if best.get("strategy_version") != STRATEGY_VERSION:
            reject(asset, best, "Screened with an outdated strategy version; rescreen required.")
            continue
        if now - as_of > timedelta(days=risk.maximum_screening_age_days):
            reject(asset, best, "Screening result is older than the freshness limit.")
            continue
        if (number(best.get("opportunity_score")) or 0) < risk.minimum_opportunity_score:
            reject(asset, best, "Opportunity score below the configured minimum.")
            continue
        risk_score = number(best.get("risk_score"))
        if risk_score is None or best.get("risk_checks_available", 0) < 2:
            reject(asset, best, "Fewer than two risk checks are observable; risk is unknown.")
            continue
        if risk_score > risk.maximum_risk_score:
            reject(asset, best, "Risk score above the configured maximum.")
            continue
        if (number(best.get("data_quality_score")) or 0) < risk.minimum_data_quality:
            reject(asset, best, "Data quality below the configured minimum.")
            continue
        snapshot = await latest_snapshot(store, asset_id, "live")
        if snapshot is None or snapshot.quote.price is None:
            reject(asset, best, "No current live price is stored.")
            continue
        age_limit = timedelta(
            hours=min(48, risk.maximum_price_age_hours)
            if asset.get("asset_type") == "crypto"
            else risk.maximum_price_age_hours
        )
        if now - snapshot.quote.as_of > age_limit:
            reject(asset, best, "Price observation is stale.")
            continue
        fx = await fx_at(store, snapshot.quote.currency, now)
        if fx is None:
            reject(asset, best, f"No {snapshot.quote.currency}→GBP rate within seven days.")
            continue
        metrics = best.get("metrics") or {}
        liquidity = number(metrics.get("daily_turnover_gbp"))
        liquidity_basis = "average daily turnover"
        if liquidity is None and asset.get("asset_type") == "crypto":
            cap = number(metrics.get("market_cap_gbp"))
            if cap is not None and cap >= CRYPTO_MARKET_CAP_LIQUIDITY_GBP:
                liquidity, liquidity_basis = cap, "market capitalisation proxy (no volume data)"
        if liquidity is None:
            reject(asset, best, "Liquidity cannot be verified (no turnover evidence).")
            continue
        if liquidity_basis == "average daily turnover" and liquidity < float(
            risk.minimum_liquidity_gbp
        ):
            reject(asset, best, "Average daily turnover below the liquidity minimum.")
            continue
        instrument = await store.get("broker_instruments", f"{broker.broker_id}:{asset_id}")
        status = eligibility.assess(asset, True, None, broker, restrictions, instrument, imported)
        if status["status"] == "ineligible":
            reject(asset, best, "Not eligible: " + " ".join(status["reasons"]))
            continue
        if status["status"] == "unverified" and not broker.allow_unverified_instruments:
            reject(asset, best, "Broker availability unverified and unverified access disallowed.")
            continue
        sector = default_sector(asset)
        secondary = [
            value
            for value in (
                number(best.get("financial_strength_score")),
                number(best.get("growth_score")),
                number(best.get("valuation_score")),
            )
            if value is not None
        ]
        currency = snapshot.quote.currency
        fractional = status["fractional"]
        candidate = Candidate(
            asset_id=asset_id,
            ticker=asset["ticker"],
            category=best["category"],
            risk_tier=best["risk_tier"],
            sector=sector,
            currency=currency,
            opportunity=number(best["opportunity_score"]) or 0,
            risk=risk_score,
            data_quality=number(best["data_quality_score"]) or 0,
            price_gbp=snapshot.quote.price * fx,
            fractional=broker.supports_fractional if fractional is None else bool(fractional),
            minimum_order_gbp=status["minimum_order_gbp"],
            tiebreak=sum(secondary) / len(secondary) if secondary else 0.0,
            fx_fee_rate=(
                Decimal(str(broker.fx_fee_pct)) / 100
                if currency not in {"GBP", "GBX"}
                else Decimal(0)
            ),
        )
        output.candidates.append(candidate)
        output.details[asset_id] = {
            "asset": asset,
            "result": best,
            "also_eligible_for": sorted(r["strategy"] for r in eligible if r is not best),
            "price": snapshot.quote.price,
            "price_currency": currency,
            "price_as_of": snapshot.quote.as_of,
            "price_source": snapshot.quote.source,
            "fx_to_gbp": fx,
            "liquidity_gbp": liquidity,
            "liquidity_basis": liquidity_basis,
            "eligibility": status,
            "composite": round(candidate.composite(), 4),
            "thesis": thesis_text(best, asset["name"]),
            "valuation": valuation_text(best, asset.get("asset_type", "stock")),
        }
    output.stats = {
        "screened_assets": screened_assets,
        "screening_results": len(results),
        "status_counts": status_counts,
        "admitted_candidates": len(output.candidates),
        "rejected_after_screen": len(output.rejections),
        "strategy_version": STRATEGY_VERSION,
    }
    return output
