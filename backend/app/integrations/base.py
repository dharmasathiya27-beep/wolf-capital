"""Small shared controls for third-party provider traffic."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Protocol

from .catalog import AssetDefinition
from .schemas import Period, Snapshot

logger = logging.getLogger(__name__)


class ProviderError(Exception):
    """A safe error for API responses, excluding upstream bodies and credentials."""

    def __init__(self, message: str, *, retryable: bool = False, retry_after: float = 0) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = min(max(retry_after, 0), 10)


class MarketDataProvider(Protocol):
    async def snapshot(self, asset: AssetDefinition, period: Period) -> Snapshot: ...

    async def aclose(self) -> None: ...


class RateLimiter:
    """Serialize request starts; conservative per-process rate, not a global quota."""

    def __init__(self, minimum_interval: float) -> None:
        self.minimum_interval = minimum_interval
        self._lock = asyncio.Lock()
        self._next_request = 0.0

    async def wait(self) -> None:
        async with self._lock:
            delay = self._next_request - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            self._next_request = time.monotonic() + self.minimum_interval


async def with_retry[T](operation: Callable[[], Awaitable[T]], attempts: int = 3) -> T:
    """Retry transient failures only, with bounded exponential backoff."""
    for attempt in range(attempts):
        try:
            return await operation()
        except ProviderError as exc:
            if not exc.retryable or attempt == attempts - 1:
                raise
            delay = max(min(0.5 * 2**attempt, 4), exc.retry_after)
            logger.warning("market_provider_retry", extra={"attempt": attempt + 1, "delay": delay})
            await asyncio.sleep(delay)
    raise AssertionError("retry loop must return or raise")
