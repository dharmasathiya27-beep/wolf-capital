import asyncio

import httpx
import pytest

from backend.app.integrations import ASSETS_BY_ID, ProviderError
from backend.app.integrations.news import OfficialNewsProvider, parse_feed
from backend.app.integrations.sec import SECProvider, annual_records


def payload():  # type: ignore[no-untyped-def]
    def entries(values):  # type: ignore[no-untyped-def]
        return {
            "units": {
                "USD": [
                    {
                        "start": f"{year}-01-01",
                        "end": f"{year}-12-31",
                        "filed": f"{year + 1}-02-01",
                        "val": value,
                        "fp": "FY",
                        "form": "10-K",
                        "accn": f"{year}-test",
                    }
                    for year, value in values
                ]
            }
        }

    return {
        "cik": 789019,
        "facts": {
            "us-gaap": {
                "Revenues": entries([(2023, 100), (2024, 120)]),
                "NetIncomeLoss": entries([(2023, 10), (2024, 12)]),
            }
        },
    }


def test_sec_normalizes_annual_evidence_and_protects_contact_configuration() -> None:
    requests = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert request.headers["user-agent"] == "Wolf Capital test test@example.com"
        return httpx.Response(200, json=payload())

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            missing = SECProvider(None, client=client)
            with pytest.raises(ProviderError, match="SEC_USER_AGENT"):
                await missing.fundamentals(ASSETS_BY_ID["msft"])
            assert requests == []
            provider = SECProvider("Wolf Capital test test@example.com", client=client)
            result = await provider.fundamentals(ASSETS_BY_ID["msft"])
            assert result["revenue_growth"] == pytest.approx(0.2)
            assert result["records"][1]["revenue"] == "120"
            assert result["total_debt"] is None
            assert result["validation_status"] == "validated"
            with pytest.raises(ProviderError, match="CIK"):
                await provider.fundamentals(ASSETS_BY_ID["xlon-rr"])
            await provider.aclose()
            assert not client.is_closed

    asyncio.run(scenario())


def test_sec_excludes_quarterly_durations_and_nonfinancial_units() -> None:
    raw = payload()
    observation = raw["facts"]["us-gaap"]["Revenues"]["units"]["USD"][0]
    observation["start"] = "2023-10-01"
    records = annual_records(raw, "0000789019")
    previous = next(row for row in records if row["reporting_period"] == "2023-12-31")
    assert previous.get("revenue") is None
    assert previous["net_income"] == "10"


def test_official_rss_deduplicates_links_and_rejects_unsafe_content() -> None:
    item = """<item><title>Official announcement</title>
    <link>https://www.sec.gov/newsroom/press-releases/test</link>
    <pubDate>Wed, 01 Jan 2025 12:00:00 GMT</pubDate></item>"""
    rows = parse_feed(f"<rss><channel>{item}{item}</channel></rss>".encode(), "SEC")
    assert len(rows) == 1
    assert rows[0]["untrusted_content"] is True
    assert rows[0]["asset_ids"] == []
    with pytest.raises(ProviderError, match="prohibited"):
        parse_feed(b'<!DOCTYPE rss [<!ENTITY x "text">]><rss/>', "SEC")
    assert (
        parse_feed(item.replace("https://www.sec.gov/", "https://evil.example/").encode(), "SEC")
        == []
    )


def test_official_news_disallows_arbitrary_urls() -> None:
    async def scenario() -> None:
        provider = OfficialNewsProvider("Wolf test test@example.com")
        with pytest.raises(ProviderError, match="allowlisted"):
            await provider.collect("https://internal.example/")
        await provider.aclose()

    asyncio.run(scenario())
