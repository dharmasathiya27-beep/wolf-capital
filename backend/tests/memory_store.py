"""Test-only repository double; the running application always uses Async PyMongo."""

import asyncio
import copy
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from backend.app.database.store import Document, Key, from_bson, to_bson


def matches(document: Document, filters: Document) -> bool:
    for key, wanted in filters.items():
        if key == "$or":
            if not any(matches(document, branch) for branch in wanted):
                return False
            continue
        actual = document.get(key)
        if isinstance(wanted, dict):
            for operator, value in wanted.items():
                if operator == "$in" and actual not in value:
                    return False
                if operator == "$ne" and actual == value:
                    return False
                if operator in {"$gte", "$gt", "$lte", "$lt"}:
                    if actual is None:
                        return False
                    valid = {
                        "$gte": actual >= value,
                        "$gt": actual > value,
                        "$lte": actual <= value,
                        "$lt": actual < value,
                    }
                    if not valid[operator]:
                        return False
                if operator == "$regex" and not re.search(
                    value, str(actual or ""), re.IGNORECASE if wanted.get("$options") == "i" else 0
                ):
                    return False
        elif actual != wanted:
            return False
    return True


class MemoryStore:
    def __init__(self) -> None:
        self.documents: dict[tuple[str, Key], Document] = {}
        self.leases: dict[str, tuple[str, datetime]] = {}
        self.lock = asyncio.Lock()

    async def initialize(self) -> None:
        pass

    async def close(self) -> None:
        pass

    async def ping(self) -> None:
        pass

    async def get(self, collection: str, key: Key) -> Document | None:
        return copy.deepcopy(self.documents.get((collection, key)))

    async def put(
        self, collection: str, key: Key, document: Document, *, if_absent: bool = False
    ) -> bool:
        exists = (collection, key) in self.documents
        if not exists or not if_absent:
            self.documents[collection, key] = from_bson(to_bson({**document, "id": key}))
        return not exists

    async def find(
        self,
        collection: str,
        filters: Document | None = None,
        *,
        sort: list[tuple[str, int]] | None = None,
        limit: int = 100,
        skip: int = 0,
    ) -> list[Document]:
        values = [
            copy.deepcopy(doc)
            for (name, _), doc in self.documents.items()
            if name == collection and matches(doc, filters or {})
        ]
        for field, direction in reversed(sort or []):
            values.sort(
                key=lambda item: (item.get(field) is not None, item.get(field)),
                reverse=direction == -1,
            )
        return values[skip : skip + limit]

    async def delete(self, collection: str, key: Key) -> bool:
        return self.documents.pop((collection, key), None) is not None

    async def count(self, collection: str, filters: Document | None = None) -> int:
        return len(await self.find(collection, filters, limit=1000000))

    async def next_id(self, name: str) -> int:
        highest = max(
            [1000, *(int(key) for collection, key in self.documents if collection == name)]
        )
        current = await self.get("counters", name) or {"value": highest}
        current["value"] = max(current["value"], highest) + 1
        await self.put("counters", name, current)
        return int(current["value"])

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        async with self.lock:
            before = copy.deepcopy(self.documents)
            try:
                yield
            except BaseException:
                self.documents = before
                raise

    async def acquire_lease(self, key: str, owner: str, seconds: int) -> bool:
        now = datetime.now(UTC)
        existing = self.leases.get(key)
        if existing and existing[0] != owner and existing[1] > now:
            return False
        self.leases[key] = (owner, now + timedelta(seconds=seconds))
        return True

    async def release_lease(self, key: str, owner: str) -> None:
        if self.leases.get(key, (None,))[0] == owner:
            self.leases.pop(key, None)
