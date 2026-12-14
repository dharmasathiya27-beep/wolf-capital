"""The explicitly supported Phase 1 universe, not a whole-market screener."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AssetDefinition(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    ticker: str
    name: str
    asset_type: Literal["stock", "etf", "crypto"]
    currency: str
    exchange: str
    country: str
    mic: str | None = None
    isin: str | None = None
    sector: str | None = None
    industry: str | None = None
    market_cap: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)
    market_cap_currency: str | None = None
    listing_status: Literal["listed", "suspended", "delisted", "unknown"] = "unknown"
    available_providers: list[str] = Field(default_factory=list)
    last_successful_update: datetime | None = None
    data_completeness: float = Field(default=0, ge=0, le=1, allow_inf_nan=False)
    broker_accessible: bool | None = None
    cik: str | None = None
    # Fund metadata counts as evidence only when its source (factsheet, provider) is recorded.
    expense_ratio: float | None = Field(default=None, ge=0, le=0.1, allow_inf_nan=False)
    holdings_count: int | None = Field(default=None, ge=1)
    fund_metadata_source: str | None = None

    @model_validator(mode="after")
    def default_provider_metadata(self) -> "AssetDefinition":
        if not self.available_providers:
            object.__setattr__(
                self,
                "available_providers",
                ["coingecko", "yahoo"] if self.asset_type == "crypto" else ["yahoo"],
            )
        if self.mic is None:
            object.__setattr__(self, "mic", {"NASDAQ": "XNAS", "LSE": "XLON"}.get(self.exchange))
        return self


CATALOG: tuple[AssetDefinition, ...] = (
    AssetDefinition(
        id="msft",
        cik="0000789019",
        ticker="MSFT",
        name="Microsoft",
        asset_type="stock",
        currency="USD",
        exchange="NASDAQ",
        country="US",
    ),
    AssetDefinition(
        id="nvda",
        cik="0001045810",
        ticker="NVDA",
        name="Nvidia",
        asset_type="stock",
        currency="USD",
        exchange="NASDAQ",
        country="US",
    ),
    AssetDefinition(
        id="googl",
        cik="0001652044",
        ticker="GOOGL",
        name="Alphabet",
        asset_type="stock",
        currency="USD",
        exchange="NASDAQ",
        country="US",
    ),
    AssetDefinition(
        id="amzn",
        cik="0001018724",
        ticker="AMZN",
        name="Amazon",
        asset_type="stock",
        currency="USD",
        exchange="NASDAQ",
        country="US",
    ),
    AssetDefinition(
        id="aapl",
        cik="0000320193",
        ticker="AAPL",
        name="Apple",
        asset_type="stock",
        currency="USD",
        exchange="NASDAQ",
        country="US",
    ),
    AssetDefinition(
        id="avgo",
        ticker="AVGO",
        name="Broadcom",
        asset_type="stock",
        currency="USD",
        exchange="NASDAQ",
        country="US",
    ),
    AssetDefinition(
        id="amd",
        ticker="AMD",
        name="AMD",
        asset_type="stock",
        currency="USD",
        exchange="NASDAQ",
        country="US",
    ),
    AssetDefinition(
        id="meta",
        cik="0001326801",
        ticker="META",
        name="Meta Platforms",
        asset_type="stock",
        currency="USD",
        exchange="NASDAQ",
        country="US",
    ),
    AssetDefinition(
        id="vwrl-l",
        ticker="VWRL.L",
        name="Vanguard FTSE All-World UCITS ETF",
        asset_type="etf",
        currency="GBP",
        exchange="LSE",
        country="IE",
    ),
    AssetDefinition(
        id="vusa-l",
        ticker="VUSA.L",
        name="Vanguard S&P 500 UCITS ETF",
        asset_type="etf",
        currency="GBP",
        exchange="LSE",
        country="IE",
    ),
    AssetDefinition(
        id="bitcoin",
        ticker="BTC",
        name="Bitcoin",
        asset_type="crypto",
        currency="GBP",
        exchange="Aggregated",
        country="Global",
    ),
    AssetDefinition(
        id="ethereum",
        ticker="ETH",
        name="Ethereum",
        asset_type="crypto",
        currency="GBP",
        exchange="Aggregated",
        country="Global",
    ),
    AssetDefinition(
        id="xlon-rr",
        ticker="RR.L",
        name="Rolls-Royce Holdings",
        asset_type="stock",
        currency="GBX",
        exchange="LSE",
        country="GB",
        mic="XLON",
    ),
    AssetDefinition(
        id="xlon-azn",
        ticker="AZN.L",
        name="AstraZeneca",
        asset_type="stock",
        currency="GBX",
        exchange="LSE",
        country="GB",
        mic="XLON",
    ),
    AssetDefinition(
        id="xams-asml",
        ticker="ASML.AS",
        name="ASML Holding",
        asset_type="stock",
        currency="EUR",
        exchange="Euronext Amsterdam",
        country="NL",
        mic="XAMS",
    ),
    AssetDefinition(
        id="xetr-sap",
        ticker="SAP.DE",
        name="SAP",
        asset_type="stock",
        currency="EUR",
        exchange="Xetra",
        country="DE",
        mic="XETR",
    ),
    AssetDefinition(
        id="xnse-reliance",
        ticker="RELIANCE.NS",
        name="Reliance Industries",
        asset_type="stock",
        currency="INR",
        exchange="NSE",
        country="IN",
        mic="XNSE",
    ),
    AssetDefinition(
        id="xnse-tcs",
        ticker="TCS.NS",
        name="Tata Consultancy Services",
        asset_type="stock",
        currency="INR",
        exchange="NSE",
        country="IN",
        mic="XNSE",
    ),
)

ASSETS_BY_ID = {asset.id: asset for asset in CATALOG}
