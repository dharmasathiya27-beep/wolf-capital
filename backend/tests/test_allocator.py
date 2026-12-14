"""Allocator and independent validator. Candidates here are labelled test fixtures."""

import random
from dataclasses import replace
from decimal import Decimal

from backend.app.engine.allocator import Allocation, Candidate, Holding, Limits, Order, allocate
from backend.app.engine.constraints import validate_allocation

TARGETS = {"wealth_builder": 50.0, "growth": 20.0, "multibagger": 20.0, "crypto": 5.0, "cash": 5.0}
LIMITS = Limits()


def fixture_candidate(asset_id: str, category: str, score: float = 80, **kw: object) -> Candidate:
    tier = {
        "wealth_builder": "core",
        "growth": "growth",
        "multibagger": "high_risk",
        "crypto": "crypto",
    }[category]
    values: dict[str, object] = dict(
        asset_id=asset_id,
        ticker=asset_id.upper(),
        category=category,
        risk_tier=tier,
        sector={"core": "Diversified fund", "crypto": "Digital assets"}.get(tier, "Technology"),
        currency="USD",
        opportunity=score,
        risk=25.0,
        data_quality=90.0,
        price_gbp=Decimal("50"),
        fx_fee_rate=Decimal("0.0015"),
    )
    values.update(kw)
    return Candidate(**values)  # type: ignore[arg-type]


UNIVERSE = [
    fixture_candidate("fund-a", "wealth_builder", 85, currency="GBP", fx_fee_rate=Decimal(0)),
    fixture_candidate("fund-b", "wealth_builder", 75, currency="GBP", fx_fee_rate=Decimal(0)),
    fixture_candidate("growth-a", "growth", 90),
    fixture_candidate("growth-b", "growth", 80, sector="Healthcare"),
    fixture_candidate("growth-c", "growth", 72, sector="Industrials"),
    fixture_candidate("turn-a", "multibagger", 85, sector="Industrials"),
    fixture_candidate("moon-a", "multibagger", 95, risk_tier="speculative", sector="Biotech"),
    fixture_candidate("coin-a", "crypto", 80),
]


def check(
    holdings: list[Holding], cash: Decimal, contribution: Decimal, result: Allocation
) -> None:
    assert validate_allocation(holdings, cash, contribution, result, UNIVERSE, LIMITS) == []
    assert result.spent_gbp + result.cash_retained_gbp == cash + contribution
    assert result.cash_retained_gbp >= 0


def test_initial_400_portfolio_is_constrained_and_within_budget() -> None:
    result = allocate([], Decimal(0), Decimal(400), TARGETS, UNIVERSE, LIMITS)
    check([], Decimal(0), Decimal(400), result)
    assert result.spent_gbp <= Decimal(400)
    assert result.cash_retained_gbp >= Decimal(20)  # 5% reserve
    assert {order.category for order in result.orders} == {
        "wealth_builder",
        "growth",
        "multibagger",
    }
    # £20 of crypto is below the fee-efficiency floor (£1 fee ≤ 3% ⇒ £33.34): kept as cash.
    assert "crypto" in result.unplaced
    for order in result.orders:
        assert order.action == "BUY"
        cap = Decimal(200) if order.category == "wealth_builder" else Decimal(40)
        assert order.amount_gbp <= cap
    speculative = sum(o.amount_gbp for o in result.orders if o.asset_id == "moon-a")
    assert speculative <= Decimal(40)


def test_budget_increase_is_a_fresh_assessment_not_a_multiple() -> None:
    first = allocate([], Decimal(0), Decimal(400), TARGETS, UNIVERSE, LIMITS)
    holdings = [
        Holding(
            o.asset_id,
            o.asset_id,
            o.category,
            next(c.risk_tier for c in UNIVERSE if c.asset_id == o.asset_id),
            next(c.sector for c in UNIVERSE if c.asset_id == o.asset_id),
            o.amount_gbp,
            "intact",
        )
        for o in first.orders
    ]
    second = allocate(holdings, first.cash_retained_gbp, Decimal(800), TARGETS, UNIVERSE, LIMITS)
    check(holdings, first.cash_retained_gbp, Decimal(800), second)
    doubled = {o.asset_id: o.amount_gbp * 2 for o in first.orders}
    assert {o.asset_id: o.amount_gbp for o in second.orders} != doubled
    assert any(o.action == "ACCUMULATE" for o in second.orders)
    # Larger total value lifts position caps, so more distinct positions can be funded.
    assert len(second.orders) >= len(first.orders)
    # Crypto underweight accumulated across months now funds an efficient position.
    assert any(o.category == "crypto" for o in second.orders)


def test_no_candidates_retains_cash_with_reasons() -> None:
    result = allocate([], Decimal(0), Decimal(400), TARGETS, [], LIMITS)
    assert result.orders == []
    assert result.cash_retained_gbp == Decimal(400)
    assert set(result.unplaced) == {"wealth_builder", "growth", "multibagger", "crypto"}


def test_missing_category_budget_is_not_pushed_into_riskier_categories() -> None:
    only_crypto = [c for c in UNIVERSE if c.category == "crypto"]
    result = allocate([], Decimal(0), Decimal(400), TARGETS, only_crypto, LIMITS)
    assert sum(o.amount_gbp for o in result.orders) <= Decimal(20)
    assert result.cash_retained_gbp >= Decimal(379)


def test_incumbent_hysteresis_prevents_marginal_switching() -> None:
    limits = replace(LIMITS, maximum_positions_per_category=1, maximum_position_pct=Decimal(50))
    incumbent = fixture_candidate("held", "growth", 70)
    challenger = fixture_candidate("new", "growth", 76)
    holdings = [Holding("held", "HELD", "growth", "growth", "Technology", Decimal(100), "intact")]
    result = allocate(holdings, Decimal(0), Decimal(1000), TARGETS, [incumbent, challenger], limits)
    assert [o.asset_id for o in result.orders if o.category == "growth"] == ["held"]
    strong = fixture_candidate("new", "growth", 100)
    result = allocate(holdings, Decimal(0), Decimal(1000), TARGETS, [incumbent, strong], limits)
    assert [o.asset_id for o in result.orders if o.category == "growth"] == ["new"]


def test_whole_shares_and_minimum_orders_are_respected() -> None:
    expensive = fixture_candidate("pricey", "growth", 90, fractional=False, price_gbp=Decimal(500))
    result = allocate([], Decimal(0), Decimal(400), TARGETS, [expensive], LIMITS)
    assert result.orders == []
    assert "pricey" in result.skipped
    cheap = fixture_candidate("cheap", "growth", 90, fractional=False, price_gbp=Decimal("7.30"))
    result = allocate([], Decimal(0), Decimal(400), TARGETS, [cheap], LIMITS)
    assert result.orders and result.orders[0].amount_gbp % Decimal("7.30") == 0


def test_broken_thesis_exits_within_turnover_and_is_not_reinvested() -> None:
    holdings = [
        Holding("bad", "BAD", "growth", "growth", "Technology", Decimal(300), "broken", ("x",)),
        Holding("ok", "OK", "wealth_builder", "core", "Diversified fund", Decimal(700), "intact"),
    ]
    result = allocate(holdings, Decimal(0), Decimal(400), TARGETS, UNIVERSE, LIMITS)
    assert [s.asset_id for s in result.sales] == ["bad"]
    assert result.sales[0].amount_gbp <= Decimal(140)  # 10% of £1,400 turnover cap
    assert result.spent_gbp <= Decimal(400)
    check(holdings, Decimal(0), Decimal(400), result)


def test_validator_rejects_breaching_and_overspending_proposals() -> None:
    bad = Allocation(
        total_value_gbp=Decimal(400),
        available_gbp=Decimal(400),
        reserve_gbp=Decimal(20),
        orders=[
            Order("growth-a", "growth", "BUY", Decimal(200), Decimal(1), Decimal(0), 1.0),
            Order("moon-a", "multibagger", "BUY", Decimal(150), Decimal(1), Decimal(0), 1.0),
            Order("unknown", "growth", "BUY", Decimal(60), Decimal(1), Decimal(0), 1.0),
        ],
        sales=[],
        cash_retained_gbp=Decimal(-13),
        category_budgets={},
        category_current={},
    )
    problems = " ".join(validate_allocation([], Decimal(0), Decimal(400), bad, UNIVERSE, LIMITS))
    assert "exceed available" in problems
    assert "position limit" in problems
    assert "Speculative exposure" in problems
    assert "not an admissible candidate" in problems
    assert "negative" in problems


def test_randomised_scenarios_always_satisfy_the_independent_validator() -> None:
    generator = random.Random(20261214)
    categories = ["wealth_builder", "growth", "multibagger", "crypto"]
    sectors = ["Technology", "Healthcare", "Energy", "Industrials"]
    for trial in range(300):
        pool = []
        for index in range(generator.randint(0, 14)):
            category = generator.choice(categories)
            pool.append(
                fixture_candidate(
                    f"c{trial}-{index}",
                    category,
                    generator.uniform(70, 100),
                    risk=generator.uniform(0, 60),
                    sector=generator.choice(sectors),
                    risk_tier="speculative"
                    if category == "multibagger" and generator.random() < 0.4
                    else {"wealth_builder": "core", "crypto": "crypto"}.get(category, "growth"),
                    fractional=generator.random() < 0.7,
                    price_gbp=Decimal(str(round(generator.uniform(1, 400), 2))),
                    fx_fee_rate=Decimal(generator.choice(["0", "0.0015", "0.0099"])),
                )
            )
        holdings = [
            Holding(
                c.asset_id,
                c.ticker,
                c.category,
                c.risk_tier,
                c.sector,
                Decimal(str(round(generator.uniform(0, 3000), 2))),
                generator.choice(["intact", "unknown", "weakening", "deteriorating", "broken"]),
            )
            for c in pool[: generator.randint(0, len(pool))]
        ]
        cash = Decimal(str(round(generator.uniform(0, 500), 2)))
        contribution = Decimal(generator.choice([0, 100, 400, 600, 800, 1000, 5000]))
        limits = replace(
            LIMITS,
            maximum_position_pct=Decimal(generator.choice([5, 10, 20])),
            maximum_sector_pct=Decimal(generator.choice([20, 35, 60])),
            maximum_positions_per_category=generator.randint(1, 4),
            fixed_fee_gbp=Decimal(generator.choice(["0", "1.00", "2.50"])),
        )
        result = allocate(holdings, cash, contribution, TARGETS, pool, limits)
        assert validate_allocation(holdings, cash, contribution, result, pool, limits) == [], trial
        assert result.spent_gbp <= cash + contribution
