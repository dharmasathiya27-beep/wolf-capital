"""Exact GBP average-cost accounting. Not a UK tax calculation or trade executor."""

import hashlib
import json
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, localcontext
from uuid import uuid4

from pymongo.errors import OperationFailure

from backend.app.analytics.currency import to_gbp
from backend.app.core.serialization import public
from backend.app.database.store import Document, Store
from backend.app.schemas.portfolio import TransactionCreate
from backend.app.services.market import fx_at, latest_snapshot

ZERO = Decimal(0)


def cents(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def replay(transactions: list[Document]) -> Document:
    cash, invested, realised, dividends, fees = ZERO, ZERO, ZERO, ZERO, ZERO
    positions: dict[str, Document] = {}
    with localcontext() as context:
        context.prec = 40
        for item in sorted(
            transactions, key=lambda row: (row["occurred_at"], row.get("sequence", 0))
        ):
            kind = item["kind"]
            fee = Decimal(item.get("fee_gbp", 0))
            rate = item.get("fx_to_gbp")
            amount = Decimal(item["amount"]) if item.get("amount") is not None else None
            converted = (
                cents(to_gbp(amount, item["currency"], rate)) if amount is not None else ZERO
            )
            if kind == "deposit":
                cash += converted
                invested += converted
            elif kind == "withdrawal":
                cash -= converted
                invested -= converted
            elif kind == "dividend":
                cash += converted
                dividends += converted
            elif kind == "fee":
                cash -= converted
                fees += converted
            else:
                asset_id = item["asset_id"]
                position = positions.setdefault(
                    asset_id,
                    {
                        "asset_id": asset_id,
                        "quantity": ZERO,
                        "cost_basis_gbp": ZERO,
                        "currency": item["currency"],
                        "category": item.get("category"),
                    },
                )
                quantity = Decimal(item["quantity"])
                if kind == "split":
                    if position["quantity"] == 0:
                        raise ValueError("A split requires an existing position")
                    position["quantity"] *= quantity
                else:
                    gross = cents(to_gbp(quantity * Decimal(item["price"]), item["currency"], rate))
                    if kind == "buy":
                        cash -= gross + fee
                        position["quantity"] += quantity
                        position["cost_basis_gbp"] += gross + fee
                    elif kind == "sell":
                        if quantity > position["quantity"]:
                            raise ValueError(
                                "A sale cannot exceed owned shares; short selling is disabled"
                            )
                        basis = cents(position["cost_basis_gbp"] * quantity / position["quantity"])
                        position["quantity"] -= quantity
                        position["cost_basis_gbp"] -= basis
                        cash += gross - fee
                        realised += gross - fee - basis
                    fees += fee
            if cash < 0:
                raise ValueError("Transaction would make portfolio cash negative")
    return {
        "cash_gbp": cash,
        "total_invested_gbp": invested,
        "realised_pnl_gbp": realised,
        "dividends_gbp": dividends,
        "fees_gbp": fees,
        "positions": [value for value in positions.values() if value["quantity"] != 0],
    }


async def record_transaction(store: Store, portfolio_id: str, body: TransactionCreate) -> Document:
    data = body.model_dump()
    digest = hashlib.sha256(json.dumps(public(data), sort_keys=True).encode()).hexdigest()
    key = hashlib.sha256(f"{portfolio_id}:{body.idempotency_key}".encode()).hexdigest()
    for attempt in range(3):
        try:
            async with store.transaction():
                existing = await store.get("transactions", key)
                if existing:
                    if existing["input_hash"] != digest:
                        raise ValueError(
                            "Idempotency key was used with different transaction values"
                        )
                    return existing
                portfolio = await store.get("portfolios", portfolio_id)
                if portfolio is None:
                    raise ValueError("Portfolio not found")
                rows = await store.find("transactions", {"portfolio_id": portfolio_id}, limit=10000)
                if len(rows) == 10000:
                    raise ValueError("Ledger capacity requires a paginated accounting upgrade")
                record = {
                    **data,
                    "id": key,
                    "portfolio_id": portfolio_id,
                    "input_hash": digest,
                    "sequence": portfolio.get("revision", 0) + 1,
                    "recorded_at": datetime.now(UTC),
                }
                replay([*rows, record])
                portfolio["revision"] = record["sequence"]
                await store.put("portfolios", portfolio_id, portfolio)
                await store.put("transactions", key, record, if_absent=True)
                if body.fx_to_gbp is not None:
                    fx_key = f"transaction:{key}"
                    await store.put(
                        "fx_rates",
                        fx_key,
                        {
                            "currency": body.currency,
                            "date": body.occurred_at,
                            "rate_to_gbp": body.fx_to_gbp,
                            "source": "User-recorded transaction FX",
                            "retrieved_at": record["recorded_at"],
                        },
                    )
                return record
        except OperationFailure as exc:
            if not exc.has_error_label("TransientTransactionError") or attempt == 2:
                raise
    raise RuntimeError("Transaction retry exhausted")


async def portfolio_summary(store: Store, portfolio_id: str) -> Document:
    portfolio = await store.get("portfolios", portfolio_id)
    if portfolio is None:
        raise ValueError("Portfolio not found")
    rows = await store.find("transactions", {"portfolio_id": portfolio_id}, limit=10000)
    accounting = replay(rows)
    holdings = []
    known, complete = ZERO, True
    allocation: dict[str, Decimal] = {"cash": accounting["cash_gbp"]}
    exposure: dict[str, Decimal] = {"GBP": accounting["cash_gbp"]}
    limitations = [
        "Average-cost research accounting, not UK tax matching or a tax report.",
        "Valuation uses stored live observations and recorded FX; "
        "missing marks remain unavailable.",
    ]
    now = datetime.now(UTC)
    for position in accounting.pop("positions"):
        asset = await store.get("assets", position["asset_id"])
        snapshot = await latest_snapshot(store, position["asset_id"])
        valuation_currency = (
            snapshot.quote.currency
            if snapshot
            else (asset["currency"] if asset else position["currency"])
        )
        mark = None
        as_of = None
        if snapshot and snapshot.quote.price is not None:
            rate = await fx_at(store, snapshot.quote.currency, snapshot.quote.as_of)
            if rate is not None:
                mark = cents(position["quantity"] * snapshot.quote.price * rate)
                as_of = snapshot.quote.as_of
                if (now - as_of).total_seconds() > (
                    3600 if asset and asset["asset_type"] == "crypto" else 345600
                ):
                    limitations.append(f"Stored valuation for {position['asset_id']} is stale.")
        if mark is None:
            complete = False
        else:
            known += mark
        category = position.get("category") or (
            {"etf": "wealth_builder", "crypto": "crypto"}.get(
                asset["asset_type"] if asset else "stock", "growth"
            )
        )
        allocation[category] = allocation.get(category, ZERO) + (
            mark if mark is not None else position["cost_basis_gbp"]
        )
        exposure[valuation_currency] = exposure.get(valuation_currency, ZERO) + (
            mark if mark is not None else position["cost_basis_gbp"]
        )
        holdings.append(
            {
                **position,
                "currency": valuation_currency,
                "ticker": asset["ticker"] if asset else position["asset_id"],
                "market_value_gbp": mark,
                "unrealised_pnl_gbp": mark - position["cost_basis_gbp"]
                if mark is not None
                else None,
                "price_as_of": as_of,
                "category": category,
            }
        )
    basis = sum((item["cost_basis_gbp"] for item in holdings), ZERO)
    total = known + accounting["cash_gbp"] if complete else None
    return {
        "portfolio_id": portfolio_id,
        **accounting,
        "cost_basis_gbp": basis,
        "market_value_gbp": known if complete else None,
        "known_market_value_gbp": known,
        "total_value_gbp": total,
        "unrealised_pnl_gbp": known - basis if complete else None,
        "total_pnl_gbp": total - accounting["total_invested_gbp"] if total is not None else None,
        "holdings": holdings,
        "allocation": allocation,
        "currency_exposure": exposure,
        "allocation_basis": "market value where available, otherwise disclosed cost basis",
        "contribution_count": sum(row["kind"] == "deposit" for row in rows),
        "as_of": now,
        "limitations": limitations,
    }


async def create_portfolio(store: Store, name: str) -> Document:
    key = uuid4().hex
    record = {
        "id": key,
        "name": name,
        "currency": "GBP",
        "owner_id": "owner",
        "revision": 0,
        "created_at": datetime.now(UTC),
    }
    await store.put("portfolios", key, record, if_absent=True)
    return record
