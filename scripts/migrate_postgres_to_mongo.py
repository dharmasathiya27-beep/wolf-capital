"""Copy V1 records without modifying PostgreSQL; dry-run is the default."""

import argparse
import asyncio
import hashlib
import json
import os
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from backend.app.database.store import Store

TABLES = {
    "assets": "assets",
    "app_settings": "allocation_preferences",
    "financial_goals": "financial_goals",
    "watchlist": "watchlists",
    "market_snapshots": "market_snapshots",
    "historical_prices": "historical_prices",
}


def normalized(value: Any) -> Any:
    """Canonicalize exact decimals and UTC dates without binary floating conversion."""
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Non-finite legacy decimal cannot be migrated")
        exact = format(value, "f")
        if "." in exact:
            exact = exact.rstrip("0").rstrip(".")
        return {"$decimal": "0" if value == 0 else exact}
    if isinstance(value, datetime):
        aware = value if value.tzinfo else value.replace(tzinfo=UTC)
        return {"$date": aware.astimezone(UTC).isoformat(timespec="milliseconds")}
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: normalized(item) for key, item in sorted(value.items())}
    if isinstance(value, (list, tuple)):
        return [normalized(item) for item in value]
    return value


def digest(document: Any) -> str:
    encoded = json.dumps(
        normalized(document), sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(encoded.encode()).hexdigest()


def document_for(table: str, row: dict[str, Any]) -> tuple[str | int, dict[str, Any]]:
    document = dict(row)
    if table == "watchlist":
        key: str | int = str(row["asset_id"])
    elif table == "market_snapshots":
        from backend.app.database.keys import snapshot_key

        key = snapshot_key(row["asset_id"], row["period"], row["mode"])
    elif table == "historical_prices":
        from backend.app.database.keys import history_key

        key = history_key(row["asset_id"], row["date"], row["source"], row["mode"])
    else:
        key = row["id"]
    document["id"] = key
    if table in {"market_snapshots", "historical_prices"}:
        document["legacy_sql_id"] = row["id"]
    for name, value in document.items():
        if isinstance(value, date) and not isinstance(value, datetime):
            document[name] = value.isoformat()
        elif isinstance(value, datetime):
            value = value if value.tzinfo else value.replace(tzinfo=UTC)
            document[name] = value.astimezone(UTC).replace(
                microsecond=value.microsecond // 1000 * 1000
            )
        elif isinstance(value, Decimal):
            # Construction traps rounding/overflow; never silently round legacy money.
            from bson.decimal128 import Decimal128

            if Decimal128(value).to_decimal() != value:
                raise ValueError("Legacy decimal is not exactly representable as Decimal128")
    return key, document


def read_source(url: str) -> dict[str, list[dict[str, Any]]]:
    from sqlalchemy import MetaData, create_engine, select, text

    engine = create_engine(url, isolation_level="REPEATABLE READ", hide_parameters=True)
    try:
        if engine.dialect.name != "postgresql":
            raise ValueError("The migration source must be PostgreSQL")
        with engine.connect() as connection, connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            metadata = MetaData()
            metadata.reflect(bind=connection, only=list(TABLES), schema="public")
            rows: dict[str, list[dict[str, Any]]] = {}
            for name in TABLES:
                table = metadata.tables[f"public.{name}"]
                key = table.c.asset_id if name == "watchlist" else table.c.id
                rows[name] = [
                    dict(row) for row in connection.execute(select(table).order_by(key)).mappings()
                ]
            return rows
    finally:
        engine.dispose()


async def migrate(
    rows: dict[str, list[dict[str, Any]]],
    store: "Store | None" = None,
    *,
    apply: bool = False,
) -> dict[str, Any]:
    if apply and store is None:
        raise ValueError("Apply mode requires a destination store")
    assets = {row["id"] for row in rows.get("assets", [])}
    prepared: dict[str, list[tuple[str | int, dict[str, Any]]]] = {}
    manifest: dict[str, Any] = {"mode": "apply" if apply else "dry-run", "collections": {}}
    # Validate all source rows and destination conflicts before writing anything.
    for table, collection in TABLES.items():
        prepared[collection] = []
        for row in rows.get(table, []):
            if "asset_id" in row and row["asset_id"] not in assets:
                raise ValueError(f"Orphaned asset reference in {table}")
            key, document = document_for(table, row)
            prepared[collection].append((key, document))
            if apply:
                assert store is not None
                existing = await store.get(collection, key)
                if existing is not None:
                    subset = {field: existing.get(field) for field in document}
                    if digest(subset) != digest(document):
                        raise ValueError(
                            f"Destination conflict in {collection}; existing data preserved"
                        )
        manifest["collections"][collection] = {
            "count": len(prepared[collection]),
            "sha256": digest([document for _, document in prepared[collection]]),
        }
    if not apply:
        return manifest
    assert store is not None
    for collection, documents in prepared.items():
        for key, document in documents:
            await store.put(collection, key, document, if_absent=True)
        actual = []
        for key, expected in documents:
            saved = await store.get(collection, key)
            if saved is None:
                raise RuntimeError(f"Missing imported record in {collection}")
            actual.append({field: saved.get(field) for field in expected})
        if digest(actual) != manifest["collections"][collection]["sha256"]:
            raise RuntimeError(f"Migration verification failed for {collection}")
    run_id = digest(manifest["collections"])
    await store.put(
        "migration_runs",
        run_id,
        {"id": run_id, "source": "postgresql-v1", "verified_at": datetime.now(UTC), **manifest},
        if_absent=True,
    )
    manifest["verified"] = True
    return manifest


async def run(args: argparse.Namespace) -> None:
    from backend.app.core.config import Settings

    config = Settings()
    source_url = os.environ.get(args.source_env) or config.database_url
    rows = await asyncio.to_thread(read_source, source_url)
    if not args.apply:
        print(json.dumps(await migrate(rows), indent=2))
        return
    from backend.app.database.store import MongoStore

    store = MongoStore(config.mongodb_uri, args.database or config.mongodb_database)
    try:
        await store.initialize()
        print(json.dumps(await migrate(rows, store, apply=True), indent=2))
    finally:
        await store.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write and verify destination records")
    parser.add_argument(
        "--source-env", default="DATABASE_URL", help="Environment variable holding the source URL"
    )
    parser.add_argument("--database", help="Destination database; defaults to MONGODB_DATABASE")
    args = parser.parse_args()
    try:
        asyncio.run(run(args))
    except Exception as exc:
        # Never expose database URIs, statements or personal financial values.
        raise SystemExit(
            f"Migration stopped safely ({type(exc).__name__}); inspect configuration and conflicts"
        ) from None


if __name__ == "__main__":
    main()
