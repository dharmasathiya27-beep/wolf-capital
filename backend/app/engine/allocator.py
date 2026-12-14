"""Deterministic constrained allocation of a monthly contribution. Pure: no I/O.

Method (documented in docs/TARGET_ARCHITECTURE.md and docs/calculations.md):

1. Total value T = holdings + existing deployable cash + new contribution.
2. Cash reserve R = max(target cash %, minimum cash %) × T, bounded by available cash.
3. Category gap g_c = max(0, target_c × T − current_c). Investable money is shared in
   proportion to gaps (rebalancing through new money); excess follows target weights.
   A category with no admissible candidate keeps its budget as cash: money is never
   pushed into another, riskier category to look fully invested.
4. Candidates rank by composite score; holdings whose thesis is intact get a switching
   hysteresis so a marginally better score never displaces them.
5. Score-weighted water-filling across the top-n candidates, clipped by position,
   sector, speculative-tier and crypto limits, net of fixed fees and FX conversion
   costs, honouring minimum orders and whole shares when fractions are unavailable.
6. Sales are proposed only for broken/deteriorating theses or position-limit breaches,
   bounded by the turnover limit, and never reinvested within the same plan.

No expected-return forecasts are used. Monetary values are Decimal and rounded down to
pennies, so spending can never exceed available cash because of rounding.
"""

from dataclasses import dataclass, field, replace
from decimal import ROUND_DOWN, Decimal
from typing import Literal

ZERO = Decimal(0)
PENNY = Decimal("0.01")
INVESTED_CATEGORIES = ("wealth_builder", "growth", "multibagger", "crypto")
ThesisStatus = Literal["intact", "weakening", "deteriorating", "broken", "unknown"]
ScoreMode = Literal["base", "equal_scores", "double_risk_penalty"]


def down(value: Decimal) -> Decimal:
    return value.quantize(PENNY, rounding=ROUND_DOWN)


@dataclass(frozen=True)
class Limits:
    maximum_position_pct: Decimal = Decimal(10)
    maximum_fund_position_pct: Decimal = Decimal(50)
    maximum_sector_pct: Decimal = Decimal(35)
    maximum_speculative_pct: Decimal = Decimal(10)
    maximum_crypto_pct: Decimal = Decimal(10)
    minimum_cash_pct: Decimal = Decimal(5)
    maximum_turnover_pct: Decimal = Decimal(10)
    maximum_positions_per_category: int = 3
    minimum_position_gbp: Decimal = Decimal(25)
    maximum_fee_pct: Decimal = Decimal(3)
    fixed_fee_gbp: Decimal = Decimal("1.00")
    switch_threshold: float = 15.0


@dataclass(frozen=True)
class Candidate:
    asset_id: str
    ticker: str
    category: str
    risk_tier: str  # core | growth | high_risk | speculative | crypto
    sector: str
    currency: str
    opportunity: float
    risk: float
    data_quality: float
    price_gbp: Decimal | None = None  # one unit, converted with stored FX
    fractional: bool = True
    minimum_order_gbp: Decimal = Decimal("1.00")
    fx_fee_rate: Decimal = ZERO  # fraction of the amount, applied to non-GBP purchases
    tiebreak: float = 0.0  # mean of financial-strength/growth/valuation scores, 0–100

    def composite(self, mode: ScoreMode = "base") -> float:
        if mode == "equal_scores":
            return 50.0
        penalty = 100.0 if mode == "double_risk_penalty" else 200.0
        return self.opportunity * (1 - self.risk / penalty) * (self.data_quality / 100)

    @property
    def is_fund(self) -> bool:
        return self.risk_tier == "core"


@dataclass(frozen=True)
class Holding:
    asset_id: str
    ticker: str
    category: str
    risk_tier: str
    sector: str
    value_gbp: Decimal
    thesis: ThesisStatus = "unknown"
    thesis_reasons: tuple[str, ...] = ()


@dataclass
class Order:
    asset_id: str
    category: str
    action: Literal["BUY", "ACCUMULATE"]
    amount_gbp: Decimal  # invested in the security
    fee_gbp: Decimal  # fixed dealing fee
    fx_cost_gbp: Decimal  # estimated conversion cost
    rank_score: float

    @property
    def cash_used(self) -> Decimal:
        return self.amount_gbp + self.fee_gbp + self.fx_cost_gbp


@dataclass
class Sale:
    asset_id: str
    category: str
    action: Literal["REDUCE", "EXIT"]
    amount_gbp: Decimal
    reasons: list[str]


@dataclass
class Allocation:
    total_value_gbp: Decimal
    available_gbp: Decimal
    reserve_gbp: Decimal
    orders: list[Order]
    sales: list[Sale]
    cash_retained_gbp: Decimal
    category_budgets: dict[str, Decimal]
    category_current: dict[str, Decimal]
    unplaced: dict[str, list[str]] = field(default_factory=dict)
    skipped: dict[str, str] = field(default_factory=dict)

    @property
    def spent_gbp(self) -> Decimal:
        return sum((order.cash_used for order in self.orders), ZERO)


def fx_cost_for(amount: Decimal, rate: Decimal) -> Decimal:
    """Conversion cost rounded up to the penny so estimates are never understated."""
    exact = amount * rate
    rounded = exact.quantize(PENNY, rounding=ROUND_DOWN)
    return rounded + PENNY if rounded < exact else rounded


def _pct(total: Decimal, pct: Decimal) -> Decimal:
    return total * pct / 100


def propose_sales(
    holdings: list[Holding], total: Decimal, limits: Limits
) -> tuple[list[Sale], list[str]]:
    """Broken theses exit, deteriorating ones halve, oversize positions trim to the limit."""
    proposals: list[tuple[int, Sale]] = []
    for holding in holdings:
        if holding.value_gbp <= 0:
            continue
        cap_pct = (
            limits.maximum_fund_position_pct
            if holding.risk_tier == "core"
            else (limits.maximum_position_pct)
        )
        excess = holding.value_gbp - _pct(total, cap_pct)
        if holding.thesis == "broken":
            proposals.append(
                (
                    0,
                    Sale(
                        holding.asset_id,
                        holding.category,
                        "EXIT",
                        holding.value_gbp,
                        ["Investment thesis broken.", *holding.thesis_reasons],
                    ),
                )
            )
        elif holding.thesis == "deteriorating":
            proposals.append(
                (
                    1,
                    Sale(
                        holding.asset_id,
                        holding.category,
                        "REDUCE",
                        down(holding.value_gbp / 2),
                        ["Investment thesis deteriorating.", *holding.thesis_reasons],
                    ),
                )
            )
        elif excess > 0 and total > 0:
            proposals.append(
                (
                    2,
                    Sale(
                        holding.asset_id,
                        holding.category,
                        "REDUCE",
                        down(excess),
                        [f"Position exceeds the {cap_pct}% position limit."],
                    ),
                )
            )
    budget = down(_pct(total, limits.maximum_turnover_pct))
    notes = []
    sales = []
    for _, sale in sorted(proposals, key=lambda item: item[0]):
        if budget <= 0:
            notes.append(f"{sale.asset_id}: sale deferred by the monthly turnover limit.")
            continue
        if sale.amount_gbp > budget:
            notes.append(f"{sale.asset_id}: sale reduced by the monthly turnover limit.")
            sale = replace(sale, action="REDUCE", amount_gbp=budget)
        budget -= sale.amount_gbp
        sales.append(sale)
    return sales, notes


def allocate(
    holdings: list[Holding],
    cash_gbp: Decimal,
    contribution_gbp: Decimal,
    targets: dict[str, float],
    candidates: list[Candidate],
    limits: Limits,
    mode: ScoreMode = "base",
) -> Allocation:
    if cash_gbp < 0 or contribution_gbp < 0:
        raise ValueError("Cash and contribution must be non-negative")
    holding_total = sum((holding.value_gbp for holding in holdings), ZERO)
    available = cash_gbp + contribution_gbp
    total = holding_total + available
    sales, sale_notes = propose_sales(holdings, total, limits)
    sold = {sale.asset_id: sale.amount_gbp for sale in sales}

    reserve_pct = max(Decimal(str(targets.get("cash", 0))), limits.minimum_cash_pct)
    reserve = min(available, down(_pct(total, reserve_pct)))
    investable = available - reserve

    position: dict[str, Decimal] = {}
    sector: dict[str, Decimal] = {}
    tier: dict[str, Decimal] = {}
    current: dict[str, Decimal] = {name: ZERO for name in INVESTED_CATEGORIES}
    for holding in holdings:
        value = holding.value_gbp - sold.get(holding.asset_id, ZERO)
        position[holding.asset_id] = position.get(holding.asset_id, ZERO) + value
        if holding.risk_tier != "core":
            sector[holding.sector] = sector.get(holding.sector, ZERO) + value
        tier[holding.risk_tier] = tier.get(holding.risk_tier, ZERO) + value
        if holding.category in current:
            current[holding.category] += value

    weights = {name: Decimal(str(targets.get(name, 0))) for name in INVESTED_CATEGORIES}
    gaps = {name: max(ZERO, _pct(total, weights[name]) - current[name]) for name in weights}
    gap_total = sum(gaps.values(), ZERO)
    weight_total = sum(weights.values(), ZERO)
    budgets: dict[str, Decimal] = {}
    for name in INVESTED_CATEGORIES:
        if investable <= 0:
            budgets[name] = ZERO
        elif gap_total >= investable:
            budgets[name] = down(investable * gaps[name] / gap_total)
        else:
            surplus = investable - gap_total
            share = surplus * weights[name] / weight_total if weight_total else ZERO
            budgets[name] = down(gaps[name] + share)

    held_intact = {
        holding.asset_id for holding in holdings if holding.thesis in {"intact", "unknown"}
    }
    excluded_holdings = {
        holding.asset_id for holding in holdings if holding.thesis in {"deteriorating", "broken"}
    }
    orders: list[Order] = []
    unplaced: dict[str, list[str]] = {}
    skipped: dict[str, str] = {}

    def capacity(candidate: Candidate) -> Decimal:
        cap_pct = (
            limits.maximum_fund_position_pct if candidate.is_fund else limits.maximum_position_pct
        )
        caps = [_pct(total, cap_pct) - position.get(candidate.asset_id, ZERO)]
        if not candidate.is_fund:
            caps.append(_pct(total, limits.maximum_sector_pct) - sector.get(candidate.sector, ZERO))
        if candidate.risk_tier == "speculative":
            caps.append(_pct(total, limits.maximum_speculative_pct) - tier.get("speculative", ZERO))
        if candidate.risk_tier == "crypto":
            caps.append(_pct(total, limits.maximum_crypto_pct) - tier.get("crypto", ZERO))
        return max(ZERO, down(min(caps)))

    def minimum_amount(candidate: Candidate) -> Decimal:
        floor = max(limits.minimum_position_gbp, candidate.minimum_order_gbp)
        if limits.maximum_fee_pct > 0 and limits.fixed_fee_gbp > 0:
            floor = max(floor, limits.fixed_fee_gbp * 100 / limits.maximum_fee_pct)
        if not candidate.fractional and candidate.price_gbp is not None:
            floor = max(floor, candidate.price_gbp)
        return floor

    def rank(candidate: Candidate) -> float:
        bonus = limits.switch_threshold if candidate.asset_id in held_intact else 0.0
        return candidate.composite(mode) + bonus

    # Larger budgets first so scarce shared limits (sector, tier) favour core allocations.
    for category in sorted(INVESTED_CATEGORIES, key=lambda name: (-budgets[name], name)):
        budget = budgets[category]
        if budget <= 0:
            continue
        pool = sorted(
            (
                candidate
                for candidate in candidates
                if candidate.category == category and candidate.asset_id not in excluded_holdings
            ),
            key=lambda candidate: (-rank(candidate), -candidate.tiebreak, candidate.asset_id),
        )
        if not pool:
            unplaced.setdefault(category, []).append(
                "No candidate passed every evidence, eligibility and freshness gate."
            )
            continue
        maximum = limits.maximum_positions_per_category
        selected: list[tuple[Candidate, Decimal]] = []
        for candidate in pool:
            if len(selected) >= maximum:
                skipped.setdefault(candidate.asset_id, "Lower ranked than selected alternatives.")
                continue
            room = capacity(candidate)
            needed = minimum_amount(candidate)
            gross_needed = needed + limits.fixed_fee_gbp + needed * candidate.fx_fee_rate
            if room < needed:
                skipped[candidate.asset_id] = "No remaining position, sector or tier capacity."
                continue
            if budget < gross_needed * (len(selected) + 1):
                skipped.setdefault(
                    candidate.asset_id, "Category budget too small for another minimum position."
                )
                continue
            selected.append((candidate, room))
        if not selected:
            unplaced.setdefault(category, []).append(
                "Budget is below every candidate's minimum position or capacity."
            )
            continue
        # Score-weighted water-filling with per-candidate caps (in cash terms).
        weights_map = {c.asset_id: max(rank(c), 0.01) for c, _ in selected}
        cash_caps = {
            c.asset_id: room * (1 + c.fx_fee_rate) + limits.fixed_fee_gbp for c, room in selected
        }
        shares = {c.asset_id: ZERO for c, _ in selected}
        remaining = budget
        open_ids = [c.asset_id for c, _ in selected]
        for _ in range(len(selected) + 1):
            if remaining <= PENNY or not open_ids:
                break
            weight_sum = sum(weights_map[asset_id] for asset_id in open_ids)
            distributed = ZERO
            for asset_id in list(open_ids):
                portion = down(remaining * Decimal(str(weights_map[asset_id] / weight_sum)))
                room_left = cash_caps[asset_id] - shares[asset_id]
                take = min(portion, room_left)
                shares[asset_id] += take
                distributed += take
                if shares[asset_id] >= cash_caps[asset_id]:
                    open_ids.remove(asset_id)
            remaining -= distributed
            if distributed == 0:
                break
        for candidate, _ in selected:
            cash = shares[candidate.asset_id]
            amount = down((cash - limits.fixed_fee_gbp) / (1 + candidate.fx_fee_rate))
            if not candidate.fractional and candidate.price_gbp:
                units = (amount / candidate.price_gbp).to_integral_value(rounding=ROUND_DOWN)
                amount = down(units * candidate.price_gbp)
            amount = min(amount, capacity(candidate))
            if amount < minimum_amount(candidate) or amount <= 0:
                skipped[candidate.asset_id] = "Allocation fell below the minimum position size."
                continue
            fx_cost = fx_cost_for(amount, candidate.fx_fee_rate)
            while amount > 0 and amount + limits.fixed_fee_gbp + fx_cost > cash:
                amount -= (
                    PENNY
                    if candidate.fractional or not candidate.price_gbp
                    else (candidate.price_gbp)
                )
                fx_cost = fx_cost_for(amount, candidate.fx_fee_rate)
            if amount < minimum_amount(candidate) or amount <= 0:
                skipped[candidate.asset_id] = "Allocation fell below the minimum position size."
                continue
            order = Order(
                asset_id=candidate.asset_id,
                category=category,
                action="ACCUMULATE" if position.get(candidate.asset_id, ZERO) > 0 else "BUY",
                amount_gbp=amount,
                fee_gbp=limits.fixed_fee_gbp,
                fx_cost_gbp=fx_cost,
                rank_score=round(rank(candidate), 4),
            )
            orders.append(order)
            position[candidate.asset_id] = position.get(candidate.asset_id, ZERO) + amount
            if not candidate.is_fund:
                sector[candidate.sector] = sector.get(candidate.sector, ZERO) + amount
            tier[candidate.risk_tier] = tier.get(candidate.risk_tier, ZERO) + amount
        placed = sum((o.cash_used for o in orders if o.category == category), ZERO)
        if budget - placed > Decimal(1):
            unplaced.setdefault(category, []).append(
                "Part of the category budget is retained: limits, minimum sizes or whole "
                "shares prevented full placement."
            )
    spent = sum((order.cash_used for order in orders), ZERO)
    for note in sale_notes:
        unplaced.setdefault("sales", []).append(note)
    return Allocation(
        total_value_gbp=total,
        available_gbp=available,
        reserve_gbp=reserve,
        orders=orders,
        sales=sales,
        cash_retained_gbp=available - spent,
        category_budgets=budgets,
        category_current=current,
        unplaced=unplaced,
        skipped=skipped,
    )
