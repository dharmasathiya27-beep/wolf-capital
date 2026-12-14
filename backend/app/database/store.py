"""Async application persistence. Decimal128 is authoritative for stored money."""

import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Protocol, cast

from bson import Decimal128
from pymongo import AsyncMongoClient, ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.errors import CollectionInvalid, DuplicateKeyError

Document = dict[str, Any]
Key = str | int

COLLECTIONS = (
    "users",
    "assets",
    "exchanges",
    "asset_identifiers",
    "portfolios",
    "transactions",
    "watchlists",
    "financial_goals",
    "allocation_preferences",
    "market_data_metadata",
    "financial_statements",
    "screening_strategies",
    "screening_results",
    "investment_recommendations",
    "ai_research_reports",
    "news",
    "job_executions",
    "data_provider_configuration",
    "market_snapshots",
    "historical_prices",
    "fx_rates",
    "historical_valuations",
    "decision_journal",
    "counters",
    "leases",
    "migration_runs",
)


def to_bson(value: Any) -> Any:
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Non-finite money cannot be stored")
        return Decimal128(value)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise ValueError("Stored timestamps must include a timezone")
        return value.astimezone(UTC)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: to_bson(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_bson(item) for item in value]
    return value


def from_bson(value: Any) -> Any:
    if isinstance(value, Decimal128):
        return value.to_decimal()
    if isinstance(value, dict):
        result = {key: from_bson(item) for key, item in value.items() if key != "_id"}
        if "_id" in value:
            result["id"] = value["_id"]
        return result
    if isinstance(value, list):
        return [from_bson(item) for item in value]
    return value


class Store(Protocol):
    async def initialize(self) -> None: ...
    async def close(self) -> None: ...
    async def ping(self) -> None: ...
    async def get(self, collection: str, key: Key) -> Document | None: ...
    async def put(
        self, collection: str, key: Key, document: Document, *, if_absent: bool = False
    ) -> bool: ...
    async def find(
        self,
        collection: str,
        filters: Document | None = None,
        *,
        sort: list[tuple[str, int]] | None = None,
        limit: int = 100,
        skip: int = 0,
    ) -> list[Document]: ...
    async def delete(self, collection: str, key: Key) -> bool: ...
    async def count(self, collection: str, filters: Document | None = None) -> int: ...
    async def next_id(self, name: str) -> int: ...
    def transaction(self) -> Any: ...
    async def acquire_lease(self, key: str, owner: str, seconds: int) -> bool: ...
    async def release_lease(self, key: str, owner: str) -> None: ...


class MongoStore:
    def __init__(self, uri: str, database: str) -> None:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", database):
            raise ValueError("Invalid MongoDB database name")
        self.client: AsyncMongoClient[Document] = AsyncMongoClient(
            uri,
            tz_aware=True,
            serverSelectionTimeoutMS=5000,
            connectTimeoutMS=5000,
            timeoutMS=20000,
            maxPoolSize=30,
        )
        self.db = self.client[database]
        self._session: ContextVar[AsyncClientSession | None] = ContextVar(
            "mongo_session", default=None
        )

    async def initialize(self) -> None:
        await self.ping()
        for name in COLLECTIONS:
            try:
                await self.db.create_collection(name)
            except CollectionInvalid:
                pass
        indexes: dict[str, list[tuple[list[tuple[str, int]], bool]]] = {
            "users": [([("username", 1)], True)],
            "assets": [
                ([("ticker", 1), ("exchange", 1)], True),
                ([("country", 1), ("asset_type", 1), ("name", 1)], False),
            ],
            "asset_identifiers": [([("provider", 1), ("identifier", 1), ("exchange", 1)], True)],
            "transactions": [
                ([("portfolio_id", 1), ("idempotency_key", 1)], True),
                ([("portfolio_id", 1), ("occurred_at", 1)], False),
            ],
            "market_snapshots": [([("asset_id", 1), ("period", 1), ("mode", 1)], True)],
            "historical_prices": [
                ([("asset_id", 1), ("date", 1), ("source", 1), ("mode", 1)], True)
            ],
            "financial_statements": [
                ([("asset_id", 1), ("reporting_period", 1), ("source", 1)], True)
            ],
            "screening_results": [([("strategy", 1), ("asset_id", 1), ("mode", 1)], True)],
            "job_executions": [([("status", 1), ("created_at", -1)], False)],
            "decision_journal": [([("asset_id", 1), ("created_at", -1)], False)],
            "fx_rates": [([("currency", 1), ("date", 1), ("source", 1)], True)],
        }
        for collection, definitions in indexes.items():
            for fields, unique in definitions:
                await self.db[collection].create_index(fields, unique=unique)
        await self.db["leases"].create_index("expires_at", expireAfterSeconds=0)

    async def ping(self) -> None:
        await self.client.admin.command("ping")

    async def close(self) -> None:
        await self.client.close()

    async def get(self, collection: str, key: Key) -> Document | None:
        result = await self.db[collection].find_one({"_id": key}, session=self._session.get())
        return cast(Document, from_bson(result)) if result is not None else None

    async def put(
        self, collection: str, key: Key, document: Document, *, if_absent: bool = False
    ) -> bool:
        encoded: Document = to_bson(
            {name: value for name, value in document.items() if name != "id"}
        )
        encoded["_id"] = key
        if if_absent:
            result = await self.db[collection].update_one(
                {"_id": key},
                {"$setOnInsert": encoded},
                upsert=True,
                session=self._session.get(),
            )
            return result.upserted_id is not None
        result_replace = await self.db[collection].replace_one(
            {"_id": key},
            encoded,
            upsert=True,
            session=self._session.get(),
        )
        return result_replace.upserted_id is not None

    async def find(
        self,
        collection: str,
        filters: Document | None = None,
        *,
        sort: list[tuple[str, int]] | None = None,
        limit: int = 100,
        skip: int = 0,
    ) -> list[Document]:
        query = to_bson(filters or {})
        if "id" in query:
            query["_id"] = query.pop("id")
        cursor = self.db[collection].find(query, session=self._session.get())
        if sort:
            cursor = cursor.sort(
                [(field if field != "id" else "_id", direction) for field, direction in sort]
            )
        result = await cursor.skip(skip).limit(limit).to_list(length=limit)
        return cast(list[Document], from_bson(result))

    async def delete(self, collection: str, key: Key) -> bool:
        result = await self.db[collection].delete_one({"_id": key}, session=self._session.get())
        return result.deleted_count > 0

    async def count(self, collection: str, filters: Document | None = None) -> int:
        return await self.db[collection].count_documents(
            to_bson(filters or {}), session=self._session.get()
        )

    async def next_id(self, name: str) -> int:
        if name == "financial_goals":
            latest = await self.db[name].find_one(sort=[("_id", -1)])
            floor = max(1000, int(latest["_id"])) if latest else 1000
            await self.db["counters"].update_one(
                {"_id": name}, {"$max": {"value": floor}}, upsert=True
            )
        result = await self.db["counters"].find_one_and_update(
            {"_id": name},
            {"$inc": {"value": 1}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        assert result is not None
        return int(result["value"])

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        if self._session.get() is not None:
            yield
            return
        hello = await self.client.admin.command("hello")
        if not hello.get("setName") and hello.get("msg") != "isdbgrid":
            raise ValueError("Financial writes require a MongoDB replica set or sharded cluster")
        async with self.client.start_session() as session:
            token = self._session.set(session)
            try:
                async with await session.start_transaction():
                    yield
            finally:
                self._session.reset(token)

    async def acquire_lease(self, key: str, owner: str, seconds: int) -> bool:
        now = datetime.now(UTC)
        try:
            result = await self.db["leases"].find_one_and_update(
                {"_id": key, "$or": [{"expires_at": {"$lte": now}}, {"owner": owner}]},
                {"$set": {"owner": owner, "expires_at": now + timedelta(seconds=seconds)}},
                upsert=True,
                return_document=ReturnDocument.AFTER,
            )
            return result is not None
        except DuplicateKeyError:
            return False

    async def release_lease(self, key: str, owner: str) -> None:
        await self.db["leases"].delete_one({"_id": key, "owner": owner})
