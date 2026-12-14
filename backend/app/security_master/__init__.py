"""Security identities and honest coverage reporting for the configured universe."""

from collections import Counter
from collections.abc import Sequence
from typing import Any

from backend.app.integrations.catalog import AssetDefinition


def qualified_id(mic: str, local_ticker: str) -> str:
    """Exchange-qualified IDs for new listings; existing V1 IDs remain stable."""
    if len(mic) != 4 or not mic.isalnum() or not local_ticker.strip():
        raise ValueError("A four-character MIC and a local ticker are required")
    import hashlib

    digest = hashlib.sha256(f"{mic.upper()}:{local_ticker.upper()}".encode()).hexdigest()[:20]
    return f"{mic.lower()}-{digest}"


def coverage(assets: Sequence[AssetDefinition]) -> dict[str, Any]:
    return {
        "total": len(assets),
        "by_country": dict(Counter(asset.country for asset in assets)),
        "by_exchange": dict(Counter(asset.exchange for asset in assets)),
        "by_type": dict(Counter(asset.asset_type for asset in assets)),
        "broker_access_verified": sum(asset.broker_accessible is not None for asset in assets),
        "listing_status_verified": sum(asset.listing_status != "unknown" for asset in assets),
        "last_successful_update": max(
            (asset.last_successful_update for asset in assets if asset.last_successful_update),
            default=None,
        ),
        "limitations": [
            "Coverage includes only catalogued/imported securities, not every listing.",
            "Provider availability does not imply broker accessibility.",
            "Seed listing status and missing metadata remain unverified.",
        ],
    }
