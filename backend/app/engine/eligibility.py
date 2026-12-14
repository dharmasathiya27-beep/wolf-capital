"""Broker-independent investment eligibility.

A security moves through five tiers, each True (verified), False (verified not) or
None (unknown):

1. listed            – the listing is active according to reference data.
2. research_data     – fresh, sufficient evidence supports a research conclusion.
3. broker            – the owner's broker offers the instrument.
4. account           – the account type permits it (e.g. no spot crypto in an ISA).
5. restrictions      – the owner's own exclusions allow it.

Overall status is "eligible" (all True), "ineligible" (any False) or "unverified"
(otherwise). Unknown broker access is never presented as confirmed; whether the
planner may recommend unverified instruments is an explicit owner setting.
"""

from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

BrokerId = Literal["unconfirmed", "trading212", "investengine", "freetrade", "other"]
AccountType = Literal["unconfirmed", "general", "isa", "sipp"]

# Product scope only (which asset classes a broker offers as owned instruments). Fees and
# minimums change over time, so they are owner-entered settings rather than built in.
BROKER_ASSET_TYPES: dict[str, set[str] | None] = {
    "unconfirmed": None,
    "trading212": {"stock", "etf"},
    "investengine": {"etf"},
    "freetrade": {"stock", "etf"},
    "other": None,
}


class Restrictions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    excluded_asset_ids: list[str] = Field(default_factory=list, max_length=500)
    excluded_sectors: list[str] = Field(default_factory=list, max_length=100)
    excluded_countries: list[str] = Field(default_factory=list, max_length=100)
    excluded_asset_types: list[Literal["stock", "etf", "crypto"]] = Field(default_factory=list)


class BrokerProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    broker_id: BrokerId = "unconfirmed"
    account_type: AccountType = "unconfirmed"
    supports_fractional: bool = Field(
        default=True,
        description="Assumed until the owner confirms; disable to size whole shares only.",
    )
    minimum_order_gbp: Decimal = Field(default=Decimal("1.00"), ge=0, le=100000, decimal_places=2)
    fx_fee_pct: float = Field(default=0.15, ge=0, le=5, allow_inf_nan=False)
    allow_unverified_instruments: bool = Field(
        default=True,
        description="Allow recommendations whose broker availability is unknown, labelled so.",
    )


def tier_listed(asset: dict[str, Any]) -> tuple[bool | None, str | None]:
    status = asset.get("listing_status", "unknown")
    if status == "listed":
        return True, None
    if status in {"delisted", "suspended"}:
        return False, f"Listing is {status}."
    if asset.get("asset_type") == "crypto":
        return True, None  # Crypto assets have no exchange listing status.
    return None, "Listing status is not verified in reference data."


def tier_broker(
    asset: dict[str, Any],
    profile: BrokerProfile,
    instrument: dict[str, Any] | None,
    broker_catalogue_imported: bool,
) -> tuple[bool | None, str | None]:
    if instrument is not None:
        if instrument.get("tradable") is False:
            return False, f"{profile.broker_id} lists the instrument as not tradable."
        return True, None
    scope = BROKER_ASSET_TYPES.get(profile.broker_id)
    if scope is not None and asset.get("asset_type") not in scope:
        return False, f"{profile.broker_id} does not offer {asset.get('asset_type')} instruments."
    if broker_catalogue_imported:
        return False, "Not present in the imported broker instrument list."
    if asset.get("broker_accessible") is not None:
        return bool(asset["broker_accessible"]), None
    if profile.broker_id == "unconfirmed":
        return None, "No broker selected; availability must be confirmed before purchase."
    return None, "Broker instrument list not imported; availability unverified."


def tier_account(
    asset: dict[str, Any], profile: BrokerProfile, instrument: dict[str, Any] | None
) -> tuple[bool | None, str | None]:
    if profile.account_type == "unconfirmed":
        return None, "Account type not configured."
    if profile.account_type in {"isa", "sipp"} and asset.get("asset_type") == "crypto":
        return False, "Direct cryptocurrency holdings are not permitted in this account type."
    if profile.account_type == "isa" and instrument and instrument.get("isa_eligible") is False:
        return False, "Broker marks the instrument as not ISA-eligible."
    if profile.account_type == "isa" and not (instrument and instrument.get("isa_eligible")):
        return None, "ISA eligibility not confirmed for this instrument."
    return True, None


def tier_restrictions(asset: dict[str, Any], restrictions: Restrictions) -> tuple[bool, str | None]:
    if asset.get("id") in restrictions.excluded_asset_ids:
        return False, "Excluded by owner."
    if asset.get("sector") and asset["sector"] in restrictions.excluded_sectors:
        return False, f"Sector {asset['sector']} is excluded by owner."
    if asset.get("country") in restrictions.excluded_countries:
        return False, f"Country {asset.get('country')} is excluded by owner."
    if asset.get("asset_type") in restrictions.excluded_asset_types:
        return False, f"Asset type {asset.get('asset_type')} is excluded by owner."
    return True, None


def assess(
    asset: dict[str, Any],
    research_ok: bool | None,
    research_reason: str | None,
    profile: BrokerProfile,
    restrictions: Restrictions,
    instrument: dict[str, Any] | None = None,
    broker_catalogue_imported: bool = False,
) -> dict[str, Any]:
    tiers = {
        "listed": tier_listed(asset),
        "research_data": (research_ok, research_reason),
        "broker": tier_broker(asset, profile, instrument, broker_catalogue_imported),
        "account": tier_account(asset, profile, instrument),
        "restrictions": tier_restrictions(asset, restrictions),
    }
    values = [value for value, _ in tiers.values()]
    status = (
        "ineligible"
        if any(value is False for value in values)
        else "eligible"
        if all(value is True for value in values)
        else "unverified"
    )
    return {
        "status": status,
        "broker_id": profile.broker_id,
        "account_type": profile.account_type,
        "tiers": {name: value for name, (value, _) in tiers.items()},
        "reasons": [reason for _, reason in tiers.values() if reason],
        "fractional": instrument.get("fractional") if instrument else profile.supports_fractional,
        "minimum_order_gbp": (
            Decimal(str(instrument["minimum_order_gbp"]))
            if instrument and instrument.get("minimum_order_gbp") is not None
            else profile.minimum_order_gbp
        ),
    }
