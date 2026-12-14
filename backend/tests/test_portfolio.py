from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app.schemas.portfolio import TransactionCreate
from backend.app.services.portfolio import replay


def event(kind: str, *, key: str = "test", **values: object) -> dict[str, object]:
    return {
        "kind": kind,
        "currency": "GBP",
        "occurred_at": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
        "idempotency_key": key,
        **values,
    }


def test_exact_average_cost_sales_splits_dividends_and_fees() -> None:
    rows = []
    for index, body in enumerate(
        [
            event("deposit", amount="1000"),
            event("buy", asset_id="msft", quantity="10", price="20", fee_gbp="1"),
            event("sell", asset_id="msft", quantity="4", price="30", fee_gbp="1"),
            event("split", asset_id="msft", quantity="2"),
            event("dividend", amount="5"),
            event("fee", amount="2"),
            event("withdrawal", amount="100"),
        ]
    ):
        rows.append({**TransactionCreate.model_validate(body).model_dump(), "sequence": index})
    state = replay(rows)
    assert state["cash_gbp"] == Decimal("821.00")
    assert state["total_invested_gbp"] == Decimal("900.00")
    assert state["realised_pnl_gbp"] == Decimal("38.60")
    assert state["positions"][0]["quantity"] == 12
    assert state["positions"][0]["cost_basis_gbp"] == Decimal("120.60")


def test_foreign_trades_use_recorded_fx_and_gbx_is_pence() -> None:
    rows = [
        TransactionCreate.model_validate(event("deposit", amount="100")).model_dump(),
        TransactionCreate.model_validate(
            event("buy", asset_id="vwrl-l", quantity="2", price="1234.5", currency="GBX")
        ).model_dump(),
        TransactionCreate.model_validate(
            event(
                "buy", asset_id="msft", quantity="1", price="20", currency="USD", fx_to_gbp="0.79"
            )
        ).model_dump(),
    ]
    state = replay(rows)
    assert state["cash_gbp"] == Decimal("59.51")
    assert state["positions"][0]["cost_basis_gbp"] == Decimal("24.69")
    assert state["positions"][1]["cost_basis_gbp"] == Decimal("15.80")
    with pytest.raises(ValidationError):
        TransactionCreate.model_validate(
            event("buy", asset_id="msft", quantity="1", price="20", currency="USD")
        )
    with pytest.raises(ValidationError):
        TransactionCreate.model_validate(
            event(
                "buy", asset_id="vwrl-l", quantity="1", price="20", currency="GBX", fx_to_gbp="0.01"
            )
        )


def test_cash_and_short_selling_constraints() -> None:
    with pytest.raises(ValueError, match="cash negative"):
        replay(
            [
                TransactionCreate.model_validate(
                    event("buy", asset_id="msft", quantity="1", price="20")
                ).model_dump()
            ]
        )
    with pytest.raises(ValueError, match="owned shares"):
        replay(
            [
                TransactionCreate.model_validate(
                    event("sell", asset_id="msft", quantity="1", price="20")
                ).model_dump()
            ]
        )


def test_ledger_api_is_idempotent_and_failed_events_are_atomic(client: TestClient) -> None:
    path = "/api/portfolios/personal/transactions"
    deposit = event("deposit", amount="1000.37", key="deposit")
    first = client.post(path, json=deposit)
    assert first.status_code == 201
    assert client.post(path, json=deposit).json()["id"] == first.json()["id"]
    conflict = client.post(path, json={**deposit, "amount": "1001"})
    assert conflict.status_code == 422
    buy = event(
        "buy",
        asset_id="msft",
        quantity="2",
        price="100",
        currency="USD",
        fx_to_gbp="0.79",
        fee_gbp="1",
        key="buy",
    )
    assert client.post(path, json=buy).status_code == 201
    assert (
        client.post(
            path, json=event("sell", asset_id="msft", quantity="3", price="100", key="bad-sell")
        ).status_code
        == 422
    )
    rows = client.get(path).json()
    assert len(rows) == 2
    summary = client.get("/api/portfolios/personal/summary").json()
    assert summary["cash_gbp"] == "841.37"
    assert summary["cost_basis_gbp"] == "159.00"
    assert summary["market_value_gbp"] is None
    assert summary["total_value_gbp"] is None
    assert summary["unrealised_pnl_gbp"] is None
    assert summary["holdings"][0]["currency"] == "USD"


def test_invalid_and_future_transactions_are_rejected(client: TestClient) -> None:
    path = "/api/portfolios/personal/transactions"
    assert client.post(path, json=event("deposit", amount="NaN")).status_code == 422
    assert client.post(path, json=event("deposit", amount="1.001")).status_code == 422
    assert (
        client.post(
            path,
            json=event(
                "deposit",
                amount="1",
                occurred_at=(datetime.now(UTC) + timedelta(days=1)).isoformat(),
            ),
        ).status_code
        == 422
    )
