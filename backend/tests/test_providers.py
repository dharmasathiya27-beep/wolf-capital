"""Provider tests use in-memory clients; no test makes a network request."""

import asyncio
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock

import httpx
import polars as pl
import pytest
from pydantic import ValidationError

from backend.app.integrations import ASSETS_BY_ID, MarketDataService, PriceBar, Quote, Snapshot
from backend.app.integrations.base import ProviderError, RateLimiter, with_retry
from backend.app.integrations.coingecko import CoinGeckoProvider
from backend.app.integrations.fixtures import FixtureProvider
from backend.app.integrations.yahoo import YahooProvider


def run(coro):  # type: ignore[no-untyped-def]
    return asyncio.run(coro)


def test_synthetic_mode_is_explicit_and_metrics_are_missing() -> None:
    async def scenario() -> None:
        yahoo, coin = AsyncMock(), AsyncMock()
        service = MarketDataService(mode="fixture", yahoo=yahoo, coingecko=coin)
        result = await service.snapshot(ASSETS_BY_ID["msft"], "1mo")
        assert result.mode == "fixture"
        assert "SYNTHETIC" in result.warnings[0]
        assert result.quote.as_of.year == 2025
        assert result.quote.market_cap is None
        assert result.quote.pe_ratio is None
        yahoo.snapshot.assert_not_called()
        coin.snapshot.assert_not_called()
        await service.aclose()

    run(scenario())


def test_live_failure_does_not_turn_into_a_fixture() -> None:
    async def scenario() -> None:
        yahoo, coin = AsyncMock(), AsyncMock()
        yahoo.snapshot.side_effect = ProviderError("unavailable")
        service = MarketDataService(yahoo=yahoo, coingecko=coin)
        with pytest.raises(ProviderError, match="unavailable"):
            await service.snapshot(ASSETS_BY_ID["msft"])
        await service.aclose()

    run(scenario())


def test_quote_rejects_nonfinite_and_normalizes_pence_without_scaling() -> None:
    kwargs = {
        "price": Decimal("1234.50"),
        "currency": "GBp",
        "as_of": datetime.now(UTC),
        "retrieved_at": datetime.now(UTC),
        "source": "test",
        "source_url": "https://example.com",
    }
    result = Quote(**kwargs)
    assert result.currency == "GBX"
    assert result.price == Decimal("1234.50")
    with pytest.raises(ValidationError):
        Quote(**{**kwargs, "price": Decimal("NaN")})
    with pytest.raises(ValidationError):
        Quote(**{**kwargs, "as_of": datetime(2025, 1, 1)})
    with pytest.raises(ValidationError):
        PriceBar(date=date(2025, 1, 1), close=Decimal("Infinity"))


def test_yahoo_retains_gbx_and_does_not_invent_missing_metrics(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    class Ticker:
        def __init__(self, ticker):  # type: ignore[no-untyped-def]
            assert ticker == "VUSA.L"

        def history(self, **kwargs):  # type: ignore[no-untyped-def]
            assert kwargs["auto_adjust"] is False
            assert kwargs["timeout"] == 10
            return pl.DataFrame(
                {
                    "Date": [
                        datetime(2025, 1, 1, tzinfo=UTC) + timedelta(days=n) for n in range(3)
                    ],
                    "Open": [7100.0, 7200.0, 0],
                    "High": [7300.0, 7400.0, 0],
                    "Low": [7000.0, 7100.0, 0],
                    "Close": [7200.0, 7300.0, float("nan")],
                    "Volume": [100, 0, 1],
                },
            )

        def get_history_metadata(self):  # type: ignore[no-untyped-def]
            return {
                "currency": "GBp",
                "regularMarketPrice": 7321.5,
                "regularMarketTime": 1735833600,
            }

        def get_info(self):  # type: ignore[no-untyped-def]
            return {
                "marketCap": 123456,
                "trailingPE": float("inf"),
                "trailingAnnualDividendYield": 0.02,
                "regularMarketVolume": 0,
            }

    monkeypatch.setattr("backend.app.integrations.yahoo.yf.Ticker", Ticker)

    async def scenario() -> None:
        provider = YahooProvider()
        result = await provider.snapshot(ASSETS_BY_ID["vusa-l"], "1mo")
        assert result.quote.currency == "GBX"
        assert result.quote.price == Decimal("7321.5")
        assert result.quote.market_cap_currency == "GBP"
        assert result.quote.volume == 0
        assert result.quote.pe_ratio is None
        assert result.quote.dividend_yield == 0.02
        assert len(result.history) == 2
        assert result.history[1].volume == 0
        assert any("Rejected 1" in warning for warning in result.warnings)
        await provider.aclose()

    run(scenario())


def test_coingecko_uses_gbp_samples_and_never_synthesizes_ohlc() -> None:
    requests = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert request.url.params["vs_currency"] == "gbp"
        assert request.headers["x-cg-demo-api-key"] == "private-test-key"
        assert "private-test-key" not in str(request.url)
        if request.url.path.endswith("/markets"):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "bitcoin",
                        "current_price": 100.25,
                        "market_cap": None,
                        "total_volume": 12345.67,
                        "last_updated": "2025-01-02T12:00:00Z",
                    }
                ],
            )
        return httpx.Response(
            200,
            json={
                "prices": [
                    [1735819200000, 101],
                    [1735776000000, 100],
                    [1735689600000, 99],
                    [1735862400000, -1],
                ]
            },
        )

    async def scenario() -> None:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handle), base_url="https://api.coingecko.com/api/v3/"
        ) as client:
            provider = CoinGeckoProvider(api_key="private-test-key", client=client)
            provider._limiter = RateLimiter(0)
            result = await provider.snapshot(ASSETS_BY_ID["bitcoin"], "1mo")
            assert result.quote.currency == "GBP"
            assert result.quote.price == Decimal("100.25")
            assert result.quote.market_cap is None
            assert result.quote.volume is None
            assert len(result.history) == 2
            assert result.history[1].close == 101
            assert result.history[1].open is None
            assert result.history[1].volume is None
            assert result.history[0].date == date(2025, 1, 1)
            await provider.aclose()
            assert not client.is_closed
        assert len(requests) == 2

    run(scenario())


def test_crypto_falls_back_to_a_live_source_and_records_it() -> None:
    async def scenario() -> None:
        asset = ASSETS_BY_ID["bitcoin"]
        observation = await FixtureProvider().snapshot(asset, "1mo")
        observation.mode = "live"
        observation.quote.as_of = datetime.now(UTC) - timedelta(hours=3)
        observation.quote.source = "Yahoo Finance / yfinance"
        observation.warnings = []
        yahoo, coin = AsyncMock(), AsyncMock()
        yahoo.snapshot.return_value = observation
        coin.snapshot.side_effect = ProviderError("HTTP 429")
        service = MarketDataService(yahoo=yahoo, coingecko=coin)
        result = await service.snapshot(asset, "1mo")
        assert result.mode == "live"
        assert any("CoinGecko unavailable" in warning for warning in result.warnings)
        assert any("stale" in warning for warning in result.warnings)
        await service.aclose()

    run(scenario())


def test_coingecko_retries_transient_status_but_not_auth(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    async def scenario() -> None:
        for status, expected_attempts in [(429, 3), (503, 3), (401, 1)]:
            calls = 0

            def handle(request: httpx.Request, status: int = status) -> httpx.Response:
                nonlocal calls
                calls += 1
                return httpx.Response(status)

            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handle), base_url="https://example.com/"
            ) as client:
                provider = CoinGeckoProvider(client=client)
                provider._limiter = RateLimiter(0)
                with pytest.raises(ProviderError, match=f"HTTP {status}"):
                    await provider.snapshot(ASSETS_BY_ID["bitcoin"], "1mo")
                assert calls == expected_attempts

    monkeypatch.setattr("backend.app.integrations.base.asyncio.sleep", AsyncMock())
    run(scenario())


def test_cache_deduplicates_and_does_not_leak_mutations() -> None:
    async def scenario() -> None:
        observation = await FixtureProvider().snapshot(ASSETS_BY_ID["msft"], "1mo")
        observation.mode = "live"
        observation.quote.as_of = datetime.now(UTC)
        yahoo, coin = AsyncMock(), AsyncMock()
        yahoo.snapshot.return_value = observation
        service = MarketDataService(yahoo=yahoo, coingecko=coin)
        results = await asyncio.gather(
            *[service.snapshot(ASSETS_BY_ID["msft"], "1mo") for _ in range(3)]
        )
        results[0].warnings.append("caller edit")
        cached = await service.snapshot(ASSETS_BY_ID["msft"], "1mo")
        assert "caller edit" not in cached.warnings
        yahoo.snapshot.assert_awaited_once()
        await service.aclose()

    run(scenario())


def test_retry_backoff_is_bounded(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    operation = AsyncMock(side_effect=ProviderError("rate limit", retryable=True, retry_after=999))
    sleep = AsyncMock()
    monkeypatch.setattr("backend.app.integrations.base.asyncio.sleep", sleep)
    with pytest.raises(ProviderError):
        run(with_retry(operation))
    assert operation.await_count == 3
    assert [call.args[0] for call in sleep.await_args_list] == [10, 10]


def test_total_timeout_includes_live_source_fallback() -> None:
    async def scenario() -> None:
        cancelled = asyncio.Event()

        async def wait_forever(*args):  # type: ignore[no-untyped-def]
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        yahoo, coin = AsyncMock(), AsyncMock()
        coin.snapshot.side_effect = ProviderError("CoinGecko unavailable")
        yahoo.snapshot.side_effect = wait_forever
        service = MarketDataService(yahoo=yahoo, coingecko=coin, snapshot_timeout=0.01)
        with pytest.raises(ProviderError, match="retrieval timed out"):
            await service.snapshot(ASSETS_BY_ID["bitcoin"])
        coin.snapshot.assert_awaited_once()
        yahoo.snapshot.assert_awaited_once()
        assert cancelled.is_set()
        await service.aclose()

    run(scenario())


def test_snapshot_rejects_future_observations_and_impossible_ohlc() -> None:
    async def scenario() -> None:
        observation = await FixtureProvider().snapshot(ASSETS_BY_ID["msft"], "1mo")
        kwargs = observation.model_dump()
        future_date = (observation.quote.retrieved_at + timedelta(days=2)).date()
        kwargs["history"] = [{"date": future_date, "close": "100"}]
        with pytest.raises(ValidationError, match="future observations"):
            Snapshot.model_validate(kwargs)
        quote = observation.quote.model_dump()
        quote["as_of"] = observation.quote.retrieved_at + timedelta(hours=1)
        with pytest.raises(ValidationError, match="after retrieval"):
            Quote.model_validate(quote)
        with pytest.raises(ValidationError, match="must not exceed high"):
            PriceBar(date=date(2025, 1, 1), close=Decimal(101), high=Decimal(100))

    run(scenario())


def test_yahoo_crypto_does_not_mislabel_turnover_as_traded_units(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    class Ticker:
        def __init__(self, ticker):  # type: ignore[no-untyped-def]
            assert ticker == "BTC-GBP"

        def history(self, **kwargs):  # type: ignore[no-untyped-def]
            return pl.DataFrame(
                {"Date": [datetime(2025, 1, 1, tzinfo=UTC)], "Close": [100], "Volume": [123456]}
            )

        def get_history_metadata(self):  # type: ignore[no-untyped-def]
            return {"currency": "GBP", "regularMarketPrice": 100, "regularMarketTime": 1735833600}

        def get_info(self):  # type: ignore[no-untyped-def]
            return {"regularMarketVolume": 123456}

    monkeypatch.setattr("backend.app.integrations.yahoo.yf.Ticker", Ticker)

    async def scenario() -> None:
        provider = YahooProvider()
        result = await provider.snapshot(ASSETS_BY_ID["bitcoin"], "1mo")
        assert result.quote.volume is None
        assert result.history[0].volume is None
        assert "unavailable" in result.quote.volume_unit
        assert any("volume units are not verified" in warning for warning in result.warnings)
        await provider.aclose()

    run(scenario())


def test_yahoo_third_party_boundary_preserves_datetime_index(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    # Only the constructed third-party response uses a Pandas representation.
    external = (
        pl.DataFrame(
            {
                "Date": [datetime(2025, 1, 2, tzinfo=UTC), datetime(2025, 1, 1, tzinfo=UTC)],
                "Close": [101.5, 100.25],
            }
        )
        .to_pandas()
        .set_index("Date")
    )

    class Ticker:
        def __init__(self, ticker):  # type: ignore[no-untyped-def]
            pass

        def history(self, **kwargs):  # type: ignore[no-untyped-def]
            return external

        def get_history_metadata(self):  # type: ignore[no-untyped-def]
            return {"currency": "USD"}

        def get_info(self):  # type: ignore[no-untyped-def]
            return {}

    monkeypatch.setattr("backend.app.integrations.yahoo.yf.Ticker", Ticker)

    async def scenario() -> None:
        provider = YahooProvider()
        result = await provider.snapshot(ASSETS_BY_ID["msft"], "1mo")
        assert [bar.date.day for bar in result.history] == [1, 2]
        assert result.quote.price == Decimal("101.5")
        assert result.quote.as_of == datetime(2025, 1, 2, tzinfo=UTC)
        await provider.aclose()

    run(scenario())
