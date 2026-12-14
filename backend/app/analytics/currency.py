from decimal import Decimal


def to_gbp(amount: Decimal, currency: str, fx_to_gbp: Decimal | None = None) -> Decimal:
    """Convert quote units to GBP; FX is explicitly GBP per one foreign currency unit."""
    if not amount.is_finite():
        raise ValueError("Amount must be finite")
    if currency in {"GBX", "GBp"}:
        return amount / 100
    if currency == "GBP":
        return amount
    if fx_to_gbp is None or not fx_to_gbp.is_finite() or fx_to_gbp <= 0:
        raise ValueError("A positive observed FX rate is required for foreign currencies")
    return amount * fx_to_gbp
