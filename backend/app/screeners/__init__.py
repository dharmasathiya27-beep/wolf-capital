"""Deterministic, strategy-specific research filters, never success probabilities.

Version 2 (December 2026) changes from version 1:
- Rules are either *required* or *optional*. A missing required metric makes the
  result `insufficient_data`. Missing optional metrics are excluded from the score
  denominator and lower data quality; they never count as passes or as zero.
- At least 60% of a strategy's rule weight must be observable for a score.
- Market capitalisation and average daily turnover are converted to GBP with stored
  FX evidence, so non-UK listings can be compared.
- Financial-strength, growth and valuation checklists are reported separately.
- Gate rules define the strategy itself (e.g. the small-cap market-capitalisation
  band): failing a gate makes the security ineligible regardless of other passes.
"""

import hashlib
import json
import math
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from backend.app.analytics.prices import summarize_prices
from backend.app.engine.scoring import dimension_scores, number
from backend.app.integrations import AssetDefinition, Snapshot

STRATEGY_VERSION = 2
ELIGIBILITY_THRESHOLD = 70.0
MINIMUM_OBSERVABLE_WEIGHT = 60.0

# Each rule is (metric, minimum, maximum, weight). Bounds are research assumptions,
# not empirically calibrated. Owner overrides are validated in `evaluate`.
STRATEGIES: dict[str, dict[str, Any]] = {
    "wealth_builder": {
        "types": {"etf"},
        "category": "wealth_builder",
        "risk_tier": "core",
        "description": "Low-cost diversified funds with contained volatility and drawdown.",
        "gates": {"observations"},
        "required": {"annualized_volatility_20", "max_drawdown", "observations"},
        "rules": [
            ("expense_ratio", 0, 0.005, 20),
            ("holdings_count", 100, None, 10),
            ("annualized_volatility_20", 0, 0.30, 25),
            ("max_drawdown", -0.35, 0, 20),
            ("observations", 200, None, 15),
            ("daily_turnover_gbp", 100_000, None, 10),
        ],
    },
    "growth": {
        "types": {"stock"},
        "category": "growth",
        "risk_tier": "growth",
        "description": "Established companies with growing revenue, margins and free cash flow.",
        "gates": set(),
        "required": {"revenue_growth", "operating_margin", "free_cash_flow"},
        "rules": [
            ("revenue_growth", 0.08, None, 30),
            ("operating_margin", 0.1, None, 20),
            ("free_cash_flow", 0.01, None, 20),
            ("debt_to_equity", 0, 2, 10),
            ("earnings_growth", 0.05, None, 10),
            ("max_drawdown", -0.5, 0, 10),
        ],
    },
    "turnaround": {
        "types": {"stock"},
        "category": "multibagger",
        "risk_tier": "high_risk",
        "description": "Evidence of operating recovery: improving margins, cash flow and debt.",
        "gates": {"operating_margin_change"},
        "required": {"operating_margin_change", "revenue_growth"},
        "rules": [
            ("operating_margin_change", 0.02, None, 35),
            ("revenue_growth", 0, None, 15),
            ("fcf_growth", 0, None, 20),
            ("debt_growth", None, 0, 15),
            ("free_cash_flow", 0.01, None, 15),
        ],
    },
    "emerging_growth": {
        "types": {"stock"},
        "category": "multibagger",
        "risk_tier": "high_risk",
        "description": "Smaller companies with rapid revenue growth and contained dilution.",
        "gates": {"market_cap_gbp", "revenue_growth"},
        "required": {"market_cap_gbp", "revenue_growth"},
        "rules": [
            ("market_cap_gbp", 0, 10_000_000_000, 15),
            ("revenue_growth", 0.2, None, 35),
            ("gross_margin", 0.3, None, 20),
            ("share_dilution", None, 0.1, 15),
            ("daily_turnover_gbp", 250_000, None, 15),
        ],
    },
    "small_cap": {
        "types": {"stock"},
        "category": "multibagger",
        "risk_tier": "high_risk",
        "description": "Profitable small companies on modest valuations with limited debt.",
        "gates": {"market_cap_gbp"},
        "required": {"market_cap_gbp", "free_cash_flow"},
        "rules": [
            ("market_cap_gbp", 50_000_000, 2_000_000_000, 20),
            ("pe_ratio", 0.01, 20, 20),
            ("free_cash_flow", 0.01, None, 30),
            ("debt_to_equity", 0, 1, 15),
            ("daily_turnover_gbp", 100_000, None, 15),
        ],
    },
    "moonshot": {
        "types": {"stock"},
        "category": "multibagger",
        "risk_tier": "speculative",
        "description": "Highly speculative growth; survival evidence (runway, dilution) required.",
        "gates": {"cash_runway_months"},
        "required": {"cash_runway_months", "revenue_growth"},
        "rules": [
            ("cash_runway_months", 24, None, 35),
            ("revenue_growth", 0.3, None, 25),
            ("share_dilution", None, 0.15, 20),
            ("daily_turnover_gbp", 1_000_000, None, 20),
        ],
    },
    "crypto": {
        "types": {"crypto"},
        "category": "crypto",
        "risk_tier": "crypto",
        "description": "Established, liquid digital assets with bounded volatility and drawdown.",
        "gates": {"observations"},
        "required": {"observations", "annualized_volatility_20", "max_drawdown"},
        "rules": [
            ("observations", 90, None, 20),
            ("annualized_volatility_20", 0, 1, 25),
            ("max_drawdown", -0.6, 0, 25),
            ("momentum_20", 0, None, 15),
            ("market_cap_gbp", 10_000_000_000, None, 15),
        ],
    },
}

# (metric, threshold, flagged when value is "above"/"below" threshold)
RISK_CHECKS: dict[str, tuple[float, str]] = {
    "debt_to_equity": (2, "above"),
    "annualized_volatility_20": (0.5, "above"),
    "max_drawdown": (-0.4, "below"),
    "share_dilution": (0.15, "above"),
    "interest_coverage": (1.5, "below"),
    "cash_runway_months": (12, "below"),
    "daily_turnover_gbp": (100_000, "below"),
}
# Asset-class calibration: equity thresholds would flag every cryptocurrency, making the
# owner's crypto allocation unreachable. These are still disclosed heuristics.
RISK_CHECK_OVERRIDES: dict[str, dict[str, tuple[float, str]]] = {
    "crypto": {
        "annualized_volatility_20": (1.0, "above"),
        "max_drawdown": (-0.7, "below"),
    },
    "etf": {
        "annualized_volatility_20": (0.3, "above"),
        "max_drawdown": (-0.35, "below"),
    },
}


def rules_hash(strategy: str) -> str:
    definition = STRATEGIES[strategy]
    canonical = json.dumps(
        {
            "rules": definition["rules"],
            "required": sorted(definition["required"]),
            "gates": sorted(definition["gates"]),
        },
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def strategy_catalog() -> list[dict[str, Any]]:
    return [
        {
            "id": key,
            "version": STRATEGY_VERSION,
            "rules_hash": rules_hash(key),
            "asset_types": sorted(value["types"]),
            "category": value["category"],
            "risk_tier": value["risk_tier"],
            "description": value["description"],
            "rules": [
                {
                    "metric": rule[0],
                    "minimum": rule[1],
                    "maximum": rule[2],
                    "weight": rule[3],
                    "required": rule[0] in value["required"],
                    "gate": rule[0] in value["gates"],
                }
                for rule in value["rules"]
            ],
            "methodology": "Opportunity = passed weight / observable weight × 100. Requires all "
            "required metrics, every gate rule passed, and "
            f"≥{MINIMUM_OBSERVABLE_WEIGHT:.0f}% observable weight; "
            f"eligible at ≥{ELIGIBILITY_THRESHOLD:.0f}. Not a probability.",
        }
        for key, value in STRATEGIES.items()
    ]


def gbp(value: Any, currency: str | None, fx_to_gbp: Decimal | None) -> float | None:
    amount = number(value)
    if amount is None or currency is None:
        return None
    if currency == "GBP":
        return amount
    if currency in {"GBX", "GBp"}:
        return amount / 100
    if fx_to_gbp is None:
        return None
    return amount * float(fx_to_gbp)


def daily_turnover(snapshot: Snapshot, observations: int = 20) -> float | None:
    """Mean close × volume over the latest observations, in quote currency."""
    bars = [bar for bar in snapshot.history[-observations:] if bar.volume is not None]
    if len(bars) < min(observations, 10):
        return None
    return sum(float(bar.close) * float(bar.volume or 0) for bar in bars) / len(bars)


def evaluate(
    asset: AssetDefinition,
    snapshot: Snapshot | None,
    fundamentals: dict[str, Any] | None,
    strategy: str,
    configuration: dict[str, dict[str, float | None]] | None = None,
    *,
    fx_to_gbp: Decimal | None = None,
    as_of: datetime | None = None,
) -> dict[str, Any]:
    """Score one security against one strategy using only evidence available at `as_of`.

    `fx_to_gbp` is GBP per unit of the snapshot quote currency (None if unknown).
    """
    if strategy not in STRATEGIES:
        raise ValueError("Unknown screening strategy")
    now = as_of or datetime.now(UTC)
    definition = STRATEGIES[strategy]
    rules = []
    known_metrics = {rule[0] for rule in definition["rules"]}
    if configuration and set(configuration) - known_metrics:
        raise ValueError("Configuration contains metrics outside this strategy")
    for metric, minimum, maximum, weight in definition["rules"]:
        override = (configuration or {}).get(metric, {})
        if set(override) - {"minimum", "maximum", "weight"}:
            raise ValueError("Unknown screening configuration field")
        minimum, maximum, weight = (
            override.get("minimum", minimum),
            override.get("maximum", maximum),
            override.get("weight", weight),
        )
        if (
            any(
                value is not None and not math.isfinite(value)
                for value in (minimum, maximum, weight)
            )
            or weight is None
            or weight < 0
            or (minimum is not None and maximum is not None and minimum > maximum)
        ):
            raise ValueError("Invalid screening bounds or weights")
        rules.append((metric, minimum, maximum, weight))
    if abs(sum(rule[3] for rule in rules) - 100) > 0.000001:
        raise ValueError("Screening weights must total 100")
    values: dict[str, Any] = {}
    sources = []
    risks: list[str] = []
    for field in ("expense_ratio", "holdings_count"):
        # Fund metadata only counts when the owner or a provider recorded its source.
        if getattr(asset, field, None) is not None and asset.fund_metadata_source:
            values[field] = getattr(asset, field)
    if asset.fund_metadata_source and values:
        sources.append({"source": asset.fund_metadata_source, "as_of": None})
    if snapshot:
        sources.append(
            {
                "source": snapshot.quote.source,
                "url": snapshot.quote.source_url,
                "as_of": snapshot.quote.as_of.isoformat(),
            }
        )
        if snapshot.mode != "live":
            risks.append("Synthetic observations cannot support investment screening.")
        else:
            values.update(
                summarize_prices(snapshot.history, 365 if asset.asset_type == "crypto" else 252)
            )
            values["pe_ratio"] = snapshot.quote.pe_ratio
            market_cap_currency = snapshot.quote.market_cap_currency
            values["market_cap_gbp"] = gbp(
                snapshot.quote.market_cap,
                market_cap_currency,
                fx_to_gbp if market_cap_currency == snapshot.quote.currency else None,
            )
            turnover = daily_turnover(snapshot)
            values["daily_turnover_gbp"] = gbp(turnover, snapshot.quote.currency, fx_to_gbp)
            age = now - snapshot.quote.as_of
            if age > (timedelta(days=2) if asset.asset_type == "crypto" else timedelta(days=4)):
                risks.append("Market observations are stale.")
    if fundamentals:
        # Financial evidence must identify when it became available and its source.
        if fundamentals.get("source") and fundamentals.get("available_at"):
            try:
                available = datetime.fromisoformat(
                    str(fundamentals["available_at"]).replace("Z", "+00:00")
                )
                if available.date() <= now.date():
                    values.update(
                        {
                            key: value
                            for key, value in fundamentals.items()
                            if key not in {"records", "limitations", "missing_fields"}
                        }
                    )
                    statement_currency = fundamentals.get("currency")
                    statement_fx = (
                        fx_to_gbp
                        if snapshot and statement_currency == snapshot.quote.currency
                        else None
                    )
                    values["free_cash_flow_gbp"] = gbp(
                        fundamentals.get("free_cash_flow"), statement_currency, statement_fx
                    )
                    if (now.date() - available.date()).days > 550:
                        risks.append("Financial evidence is stale (more than 550 days old).")
                    sources.append(
                        {
                            "source": fundamentals["source"],
                            "url": fundamentals.get("source_url"),
                            "as_of": str(fundamentals["available_at"]),
                            "reporting_period": fundamentals.get("reporting_period"),
                        }
                    )
                else:
                    risks.append("Future financial evidence was excluded.")
            except ValueError:
                risks.append("Financial evidence timestamp is invalid.")
        else:
            risks.append("Financial evidence lacks provenance and was excluded.")
    evidence = []
    missing = []
    missing_required = []
    failed_gates = []
    score = 0.0
    observable = 0.0
    for metric, minimum, maximum, weight in rules:
        value = number(values.get(metric))
        if value is None:
            missing.append(metric)
            if metric in definition["required"]:
                missing_required.append(metric)
            continue
        passed = (minimum is None or value >= minimum) and (maximum is None or value <= maximum)
        observable += weight
        score += weight if passed else 0
        if metric in definition["gates"] and not passed:
            failed_gates.append(metric)
        evidence.append(
            {
                "metric": metric,
                "value": value,
                "minimum": minimum,
                "maximum": maximum,
                "weight": weight,
                "required": metric in definition["required"],
                "gate": metric in definition["gates"],
                "passed": passed,
            }
        )
    compatible = asset.asset_type in definition["types"]
    unavailable = (
        bool(missing_required)
        or observable < MINIMUM_OBSERVABLE_WEIGHT
        or not sources
        or bool(risks)
    )
    opportunity = round(score / observable * 100, 2) if observable else None
    state = (
        "ineligible"
        if not compatible
        else "insufficient_data"
        if unavailable
        else "eligible"
        if opportunity is not None and opportunity >= ELIGIBILITY_THRESHOLD and not failed_gates
        else "ineligible"
    )
    data_risks = list(risks)  # Evidence problems only; category warnings are added below.
    # Risk is a separately disclosed checklist, not the inverse of opportunity.
    checked, flags, flagged = 0, 0, []
    risk_checks = RISK_CHECKS | RISK_CHECK_OVERRIDES.get(asset.asset_type, {})
    for metric, (threshold, direction) in risk_checks.items():
        value = number(values.get(metric))
        if value is None:
            continue
        checked += 1
        hit = value > threshold if direction == "above" else value < threshold
        if hit:
            flags += 1
            flagged.append(metric)
    if strategy == "moonshot":
        risks.append(
            "Extremely speculative research category; substantial or total loss is possible."
        )
    dimensions = dimension_scores(asset.asset_type, values)
    return {
        "strategy": strategy,
        "strategy_version": STRATEGY_VERSION,
        "rules_hash": rules_hash(strategy),
        "category": definition["category"],
        "risk_tier": definition["risk_tier"],
        "asset_id": asset.id,
        "status": state,
        "opportunity_score": opportunity if not unavailable and compatible else None,
        "risk_score": round(flags / checked * 100, 2) if checked else None,
        "risk_flags": flagged,
        "financial_strength_score": dimensions["financial_strength"]["score"],
        "growth_score": dimensions["growth"]["score"],
        "valuation_score": dimensions["valuation"]["score"],
        "dimension_checks": dimensions,
        "data_quality_score": round(observable, 2) if sources and not data_risks else 0,
        "failed_gates": failed_gates,
        "metric_completeness_score": round(len(evidence) / len(rules) * 100, 2),
        "risk_checks_available": checked,
        "risk_checks_total": len(risk_checks),
        "risk_thresholds": {
            name: {"threshold": value[0], "flag_when": value[1]}
            for name, value in risk_checks.items()
        },
        "portfolio_suitability_score": None,
        "metrics": {
            key: number(values.get(key))
            for key in (
                "latest_close",
                "pe_ratio",
                "market_cap_gbp",
                "daily_turnover_gbp",
                "annualized_volatility_20",
                "max_drawdown",
                "momentum_20",
                "rsi14",
                "total_price_return",
                "revenue_growth",
                "operating_margin",
                "debt_to_equity",
                "interest_coverage",
                "free_cash_flow_gbp",
                "cash_runway_months",
                "share_dilution",
            )
        },
        "evidence": evidence,
        "missing_fields": missing,
        "missing_required_fields": missing_required,
        "risks": risks
        + ["Portfolio suitability is assessed by the allocation engine, not the screen."],
        "as_of": now.isoformat(),
        "sources": sources,
        "methodology": f"Strategy v{STRATEGY_VERSION}: passed weight / observable weight × 100; "
        f"eligible at ≥{ELIGIBILITY_THRESHOLD:.0f} with all required metrics and "
        f"≥{MINIMUM_OBSERVABLE_WEIGHT:.0f}% observable weight. Risk: share of available risk "
        "checks flagged; missing checks are not safe. Heuristic checklists, not calibrated "
        "probabilities.",
    }
