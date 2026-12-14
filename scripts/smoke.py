"""Explicit API smoke check; --markets contacts providers through the running API."""

import argparse

import httpx

from backend.app.core.config import Settings


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument(
        "--markets", action="store_true", help="Request actual configured market data"
    )
    args = parser.parse_args()
    settings = Settings()
    token = settings.api_token.get_secret_value()
    with httpx.Client(
        base_url=args.base_url, timeout=60, headers={"Authorization": f"Bearer {token}"}
    ) as client:
        for path in (
            "/health",
            "/docs",
            "/openapi.json",
            "/api/dashboard",
            "/api/settings",
            "/api/goals",
            "/api/watchlist",
        ):
            response = client.get(path)
            response.raise_for_status()
            print(f"PASS {path}")
        for query in ("Microsoft", "Nvidia", "Alphabet", "Bitcoin", "Ethereum"):
            response = client.get("/api/assets", params={"q": query})
            response.raise_for_status()
            if not response.json():
                raise RuntimeError(f"No search results for {query}")
            print(f"PASS search: {query}")
        if args.markets:
            for asset_id in ("msft", "nvda", "googl", "bitcoin", "ethereum", "vusa-l"):
                response = client.get(f"/api/assets/{asset_id}/snapshot", params={"period": "1mo"})
                response.raise_for_status()
                snapshot = response.json()
                if not snapshot["history"] or not snapshot["quote"]["source"]:
                    raise RuntimeError(f"Incomplete snapshot for {asset_id}")
                print(
                    f"PASS {asset_id}: mode={snapshot['mode']}, "
                    f"source={snapshot['quote']['source']}, "
                    f"currency={snapshot['quote']['currency']}, "
                    f"observations={len(snapshot['history'])}"
                )


if __name__ == "__main__":
    main()
