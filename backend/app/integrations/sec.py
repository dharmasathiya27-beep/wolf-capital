"""SEC EDGAR company-facts adapter with declared contact and conservative access.

Official API: https://www.sec.gov/search-filings/edgar-application-programming-interfaces
Only comparable US-GAAP annual facts are normalized; company extensions and IFRS
remain unavailable rather than guessed. Filing-date precision is one day.
"""

import json
import re
from datetime import date
from decimal import Decimal
from typing import Any

import httpx

from backend.app.analytics.fundamentals import analyze_fundamentals

from .base import ProviderError, RateLimiter, with_retry
from .catalog import AssetDefinition
from .schemas import utc_now

TAGS = {
    "revenue": (
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
    ),
    "net_income": ("NetIncomeLoss",),
    "operating_income": ("OperatingIncomeLoss",),
    "operating_cash_flow": ("NetCashProvidedByUsedInOperatingActivities",),
    "capex": ("PaymentsToAcquirePropertyPlantAndEquipment",),
    "total_equity": (
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    ),
    "interest_expense": ("InterestExpense", "InterestExpenseNonOperating"),
    "cash": ("CashAndCashEquivalentsAtCarryingValue",),
    "gross_profit": ("GrossProfit",),
    "diluted_shares": ("WeightedAverageNumberOfDilutedSharesOutstanding",),
    # Long-term borrowings only; reported as such, never relabelled as total debt.
    "long_term_debt": ("LongTermDebtNoncurrent", "LongTermDebt"),
    # Deliberately leave total debt unknown: a lone long-term-debt tag is not total debt.
}


def annual_records(payload: dict[str, Any], cik: str) -> list[dict[str, Any]]:
    facts = payload.get("facts", {}).get("us-gaap", {})
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for metric, tags in TAGS.items():
        for tag in tags:
            for unit, observations in facts.get(tag, {}).get("units", {}).items():
                share_metric = metric == "diluted_shares"
                if (unit == "shares") != share_metric:
                    continue
                if not share_metric and unit not in {
                    "USD",
                    "GBP",
                    "EUR",
                    "INR",
                    "JPY",
                    "CAD",
                    "CHF",
                }:
                    continue
                for item in observations:
                    if item.get("form") not in {"10-K", "10-K/A"} or item.get("fp") != "FY":
                        continue
                    try:
                        end = date.fromisoformat(item["end"])
                        filed = date.fromisoformat(item["filed"])
                        if item.get("start"):
                            days = (end - date.fromisoformat(item["start"])).days
                            if not 330 <= days <= 400:
                                continue
                        elif metric not in {"total_equity", "cash", "long_term_debt"}:
                            continue
                        value = Decimal(str(item["val"]))
                        if not value.is_finite() or filed < end:
                            continue
                    except (KeyError, ValueError):
                        continue
                    accession = str(item.get("accn", ""))
                    # One record per filing period; share counts join its monetary facts.
                    key = (end.isoformat(), accession)
                    record = grouped.setdefault(
                        key,
                        {
                            "reporting_period": end.isoformat(),
                            "available_at": filed.isoformat(),
                            "currency": None if share_metric else unit,
                            "period_type": "annual",
                            "source": "SEC EDGAR companyfacts",
                            "source_url": f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
                            "accession": accession,
                        },
                    )
                    if not share_metric:
                        if record["currency"] is None:
                            record["currency"] = unit
                        elif record["currency"] != unit:
                            continue  # Never mix reporting currencies within a record.
                    if metric not in record:
                        record[metric] = str(value)
    return sorted(grouped.values(), key=lambda row: (row["reporting_period"], row["available_at"]))


class SECProvider:
    def __init__(self, user_agent: str | None, *, client: httpx.AsyncClient | None = None) -> None:
        self.user_agent = user_agent
        self._owns_client = client is None
        self.client = client or httpx.AsyncClient(timeout=httpx.Timeout(15, connect=5))
        self.limiter = RateLimiter(0.25)  # four starts/sec, below SEC's aggregate ten/sec policy

    async def fundamentals(self, asset: AssetDefinition) -> dict[str, Any]:
        if not self.user_agent or "@" not in self.user_agent:
            raise ProviderError(
                "Configure SEC_USER_AGENT with an application name and contact email"
            )
        if not asset.cik or not re.fullmatch(r"\d{1,10}", asset.cik):
            raise ProviderError("A verified SEC CIK is not configured for this security")
        cik = asset.cik.zfill(10)
        url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"

        async def fetch() -> dict[str, Any]:
            await self.limiter.wait()
            try:
                response = await self.client.get(url, headers={"User-Agent": self.user_agent or ""})
            except httpx.RequestError as exc:
                raise ProviderError("SEC EDGAR request failed", retryable=True) from exc
            if response.is_error:
                raise ProviderError(
                    f"SEC EDGAR returned HTTP {response.status_code}",
                    retryable=response.status_code in {429, 500, 502, 503, 504},
                )
            try:
                payload = json.loads(response.content, parse_float=Decimal)
                if not isinstance(payload, dict) or int(payload.get("cik", -1)) != int(cik):
                    raise ValueError("CIK mismatch")
                records = annual_records(payload, cik)
            except (ValueError, TypeError, KeyError) as exc:
                raise ProviderError("SEC EDGAR returned invalid company facts") from exc
            result = analyze_fundamentals(records)
            result.update(
                records=records,
                source="SEC EDGAR companyfacts",
                source_url=url,
                retrieved_at=utc_now().isoformat(),
                validation_status="validated",
                reporting_basis="US-GAAP annual facts; filing-date availability; "
                "no extension-tag inference",
            )
            return result

        return await with_retry(fetch)

    async def aclose(self) -> None:
        if self._owns_client:
            await self.client.aclose()
