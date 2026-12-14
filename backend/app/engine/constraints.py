"""Independent validation of a proposed allocation. Shares no logic with the allocator.

A proposal is rejected if any purchase breaches the configured limits, spends money
that is not available, buys a non-candidate, or if sales exceed the turnover limit.
Existing positions that already exceed a limit are not violations unless the proposal
adds to them.
"""

from decimal import Decimal

from backend.app.engine.allocator import Allocation, Candidate, Holding, Limits

TOLERANCE = Decimal("0.01")


def validate_allocation(
    holdings: list[Holding],
    cash_gbp: Decimal,
    contribution_gbp: Decimal,
    allocation: Allocation,
    candidates: list[Candidate],
    limits: Limits,
) -> list[str]:
    violations: list[str] = []
    by_id = {candidate.asset_id: candidate for candidate in candidates}
    available = cash_gbp + contribution_gbp
    total = sum((holding.value_gbp for holding in holdings), Decimal(0)) + available

    spent = sum(
        (order.amount_gbp + order.fee_gbp + order.fx_cost_gbp for order in allocation.orders),
        Decimal(0),
    )
    if spent > available:
        violations.append(f"Purchases and costs £{spent} exceed available £{available}.")
    if allocation.cash_retained_gbp < 0:
        violations.append("Retained cash is negative.")
    if abs(spent + allocation.cash_retained_gbp - available) > TOLERANCE:
        violations.append("Purchases, costs and retained cash do not reconcile to available cash.")
    minimum_cash = total * limits.minimum_cash_pct / 100
    if allocation.orders and allocation.cash_retained_gbp + TOLERANCE < min(
        minimum_cash, available
    ):
        violations.append("Retained cash is below the minimum cash reserve.")

    position: dict[str, Decimal] = {}
    sector: dict[str, Decimal] = {}
    tiers: dict[str, Decimal] = {}
    sold = {sale.asset_id: sale.amount_gbp for sale in allocation.sales}
    for holding in holdings:
        value = holding.value_gbp - sold.get(holding.asset_id, Decimal(0))
        position[holding.asset_id] = position.get(holding.asset_id, Decimal(0)) + value
        if holding.risk_tier != "core":
            sector[holding.sector] = sector.get(holding.sector, Decimal(0)) + value
        tiers[holding.risk_tier] = tiers.get(holding.risk_tier, Decimal(0)) + value
    bought_sectors: set[str] = set()
    bought_tiers: set[str] = set()
    seen: set[str] = set()
    for order in allocation.orders:
        candidate = by_id.get(order.asset_id)
        if candidate is None:
            violations.append(f"{order.asset_id} is not an admissible candidate.")
            continue
        if order.asset_id in seen:
            violations.append(f"{order.asset_id} appears in more than one order.")
        seen.add(order.asset_id)
        if order.amount_gbp <= 0:
            violations.append(f"{order.asset_id} has a non-positive amount.")
        if order.amount_gbp + TOLERANCE < max(
            limits.minimum_position_gbp, candidate.minimum_order_gbp
        ):
            violations.append(f"{order.asset_id} is below the minimum order size.")
        position[order.asset_id] = position.get(order.asset_id, Decimal(0)) + order.amount_gbp
        if not candidate.is_fund:
            sector[candidate.sector] = sector.get(candidate.sector, Decimal(0)) + order.amount_gbp
            bought_sectors.add(candidate.sector)
        tiers[candidate.risk_tier] = tiers.get(candidate.risk_tier, Decimal(0)) + order.amount_gbp
        bought_tiers.add(candidate.risk_tier)
        cap = limits.maximum_fund_position_pct if candidate.is_fund else limits.maximum_position_pct
        if position[order.asset_id] > total * cap / 100 + TOLERANCE:
            violations.append(f"{order.asset_id} would exceed the {cap}% position limit.")
    for name in bought_sectors:
        if sector[name] > total * limits.maximum_sector_pct / 100 + TOLERANCE:
            violations.append(
                f"Sector {name} would exceed the {limits.maximum_sector_pct}% sector limit."
            )
    if "speculative" in bought_tiers and tiers["speculative"] > (
        total * limits.maximum_speculative_pct / 100 + TOLERANCE
    ):
        violations.append(f"Speculative exposure would exceed {limits.maximum_speculative_pct}%.")
    if "crypto" in bought_tiers and tiers["crypto"] > (
        total * limits.maximum_crypto_pct / 100 + TOLERANCE
    ):
        violations.append(f"Cryptocurrency exposure would exceed {limits.maximum_crypto_pct}%.")
    turnover = sum((sale.amount_gbp for sale in allocation.sales), Decimal(0))
    if turnover > total * limits.maximum_turnover_pct / 100 + TOLERANCE:
        violations.append(
            f"Proposed sales exceed the {limits.maximum_turnover_pct}% turnover limit."
        )
    held = {holding.asset_id: holding.value_gbp for holding in holdings}
    for sale in allocation.sales:
        if sale.amount_gbp > held.get(sale.asset_id, Decimal(0)) + TOLERANCE:
            violations.append(f"{sale.asset_id} sale exceeds the current holding.")
    return violations
