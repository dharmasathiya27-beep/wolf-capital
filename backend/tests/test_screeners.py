import asyncio
from datetime import UTC, datetime

from backend.app.integrations import ASSETS_BY_ID
from backend.app.integrations.fixtures import FixtureProvider
from backend.app.screeners import STRATEGIES, evaluate, strategy_catalog
from backend.app.security_master import coverage, qualified_id


def test_strategy_rules_are_distinct_and_missing_is_not_a_recommendation() -> None:
    assert len(strategy_catalog()) == 7
    assert len({tuple(rule[0] for rule in spec["rules"]) for spec in STRATEGIES.values()}) == 7
    for strategy in STRATEGIES:
        asset = ASSETS_BY_ID[
            "bitcoin"
            if strategy == "crypto"
            else "vusa-l"
            if strategy == "wealth_builder"
            else "msft"
        ]
        result = evaluate(asset, None, None, strategy)
        assert result["status"] == "insufficient_data"
        assert result["opportunity_score"] is None
        assert result["data_quality_score"] == 0
        assert result["portfolio_suitability_score"] is None


def test_growth_screen_requires_real_provenance_and_explains_each_rule() -> None:
    facts = {
        "source": "Official test financials",
        "available_at": datetime.now(UTC).date().isoformat(),
        "revenue_growth": 0.2,
        "operating_margin": 0.25,
        "free_cash_flow": "1000000000",
        "debt_to_equity": 0.5,
    }
    result = evaluate(ASSETS_BY_ID["msft"], None, facts, "growth")
    assert result["status"] == "eligible"
    assert result["opportunity_score"] == 100
    assert len(result["evidence"]) == 4
    assert result["risk_score"] == 0
    assert result["portfolio_suitability_score"] is None
    facts.pop("available_at")
    assert evaluate(ASSETS_BY_ID["msft"], None, facts, "growth")["status"] == "insufficient_data"


def test_fixture_prices_and_unknown_broker_access_never_look_verified() -> None:
    snapshot = asyncio.run(FixtureProvider().snapshot(ASSETS_BY_ID["bitcoin"], "1y"))
    result = evaluate(ASSETS_BY_ID["bitcoin"], snapshot, None, "crypto")
    assert result["opportunity_score"] is None
    assert any("Synthetic" in risk for risk in result["risks"])
    report = coverage(list(ASSETS_BY_ID.values()))
    assert report["total"] == 18
    assert report["broker_access_verified"] == 0
    assert report["by_country"]["IN"] == 2
    assert qualified_id("XNAS", "ABC") != qualified_id("XLON", "ABC")


def test_future_fundamentals_are_excluded() -> None:
    facts = {
        "source": "future",
        "available_at": f"{datetime.now(UTC).year + 1}-01-01",
        "revenue_growth": 1,
    }
    result = evaluate(ASSETS_BY_ID["msft"], None, facts, "growth")
    assert result["status"] == "insufficient_data"
    assert any("Future" in risk for risk in result["risks"])
