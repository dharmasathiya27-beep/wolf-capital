from datetime import date, timedelta
from decimal import Decimal

import polars as pl
import pytest

from backend.app.analytics.fundamentals import analyze_fundamentals
from backend.app.analytics.lake import ParquetLake
from backend.app.analytics.prices import indicators, relative_strength, summarize_prices
from backend.app.integrations import ASSETS_BY_ID, PriceBar
from backend.app.integrations.fixtures import FixtureProvider


def bars(values):  # type: ignore[no-untyped-def]
    return [
        PriceBar(date=date(2025, 1, 1) + timedelta(days=index), close=Decimal(str(value)))
        for index, value in enumerate(values)
    ]


def test_returns_means_drawdown_and_no_short_window_invention() -> None:
    result = summarize_prices(bars([100, 110, 99]))
    assert result["total_price_return"] == pytest.approx(-0.01)
    assert result["max_drawdown"] == pytest.approx(-0.1)
    assert result["sma20"] is None
    frame = indicators(bars(range(1, 41)))
    assert frame["return"][1] == 1
    assert frame["sma20"][-1] == 30.5
    assert frame["momentum_20"][-1] == 1
    assert frame["rsi14"][-1] == 100
    assert frame["macd_signal"][32] is None
    assert frame["macd_signal"][33] is not None


def test_wilder_rsi_matches_published_seed_example() -> None:
    values = [
        44.34,
        44.09,
        44.15,
        43.61,
        44.33,
        44.83,
        45.10,
        45.42,
        45.84,
        46.08,
        45.89,
        46.03,
        45.61,
        46.28,
        46.28,
        46.00,
    ]
    result = indicators(bars(values))
    assert result["rsi14"][13] is None
    assert result["rsi14"][14] == pytest.approx(70.464135, abs=0.000001)
    assert result["rsi14"][15] == pytest.approx(66.249619, abs=0.000001)
    assert summarize_prices(bars([10] * 40))["rsi14"] == 50


def test_volatility_uses_sample_returns_and_explicit_calendar() -> None:
    values = [100 * 1.01**n for n in range(25)]
    assert summarize_prices(bars(values))["annualized_volatility_20"] == pytest.approx(0, abs=1e-12)
    assert relative_strength(bars([100, 120]), bars([100, 110]), 1) == pytest.approx(1.2 / 1.1 - 1)
    assert relative_strength(bars([100]), bars([100]), 1) is None
    with pytest.raises(ValueError):
        summarize_prices(bars(values), 0)
    with pytest.raises(ValueError):
        summarize_prices(bars([1]) * 2)
    assert summarize_prices([])["observations"] == 0


def statements():  # type: ignore[no-untyped-def]
    return [
        {
            "reporting_period": f"{year}-12-31",
            "available_at": f"{year + 1}-02-01",
            "currency": "USD",
            "period_type": "annual",
            "source": "official test evidence",
            "revenue": revenue,
            "net_income": profit,
            "operating_income": operating,
            "operating_cash_flow": cash,
            "capex": "10",
            "total_debt": "40",
            "total_equity": "80",
            "interest_expense": "2",
        }
        for year, revenue, profit, operating, cash in [
            (2023, "100", "10", "20", "30"),
            (2024, "120", "15", "30", "40"),
        ]
    ]


def test_statement_ratios_are_comparable_and_point_in_time() -> None:
    result = analyze_fundamentals(statements(), date(2025, 3, 1))
    assert result["revenue_growth"] == pytest.approx(0.2)
    assert result["earnings_growth"] == pytest.approx(0.5)
    assert result["free_cash_flow"] == "30"
    assert result["fcf_growth"] == pytest.approx(0.5)
    assert result["operating_margin"] == 0.25
    assert result["debt_to_equity"] == 0.5
    assert result["interest_coverage"] == 15
    earlier = analyze_fundamentals(statements(), date(2024, 3, 1))
    assert earlier["reporting_period"] == "2023-12-31"
    assert earlier["revenue_growth"] is None
    assert analyze_fundamentals([])["free_cash_flow"] is None


def test_statement_currency_mismatch_and_missing_values_are_not_filled() -> None:
    rows = statements()
    rows[0]["currency"] = "GBP"
    rows[1]["capex"] = None
    result = analyze_fundamentals(rows)
    assert result["revenue_growth"] is None
    assert result["free_cash_flow"] is None


def test_parquet_exact_prices_upsert_isolation_and_query_plan(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import asyncio

    snapshot = asyncio.run(FixtureProvider().snapshot(ASSETS_BY_ID["msft"], "1y"))
    snapshot.history[0].close = Decimal("123.123456789123456789")
    lake = ParquetLake(tmp_path)
    first = lake.upsert("../msft", snapshot)
    second = lake.upsert("../msft", snapshot)
    assert first["rows"] == second["rows"] == len(snapshot.history)
    assert lake.query("../msft", snapshot.quote.source, "live") == []
    rows = lake.query("../msft", snapshot.quote.source, "fixture")
    assert rows[0]["close"] == "123.123456789123456789"
    assert pl.read_parquet(first["path"])["close"].dtype == pl.String
    start, end = snapshot.history[10].date, snapshot.history[15].date
    report = lake.diagnostics("../msft", snapshot.quote.source, "fixture", start, end)
    assert report["matched_rows"] == 6
    assert report["stored_rows"] == len(snapshot.history)
    assert report["query_milliseconds"] >= 0
    assert "READ_PARQUET" in report["query_plan"]
    assert "Filters" in report["query_plan"]
    with pytest.raises(ValueError):
        lake.query("a", "b", "unknown")
    with pytest.raises(ValueError):
        lake.query("a", "b", "live", date(2025, 2, 1), date(2025, 1, 1))


def test_parquet_rejects_symlink_escape(tmp_path) -> None:  # type: ignore[no-untyped-def]
    lake = ParquetLake(tmp_path / "lake")
    path = lake._path("msft", "Yahoo", "live")
    path.symlink_to(tmp_path / "outside.parquet")
    with pytest.raises(ValueError, match="escapes"):
        lake.query("msft", "Yahoo", "live")
