"""Dramatiq actor. Every invocation owns its async client and event loop."""

import asyncio
import logging

import dramatiq
from dramatiq.brokers.redis import RedisBroker

from backend.app.core.config import get_settings
from backend.app.jobs.runner import execute_job

logger = logging.getLogger(__name__)
__all__ = ["broker", "execute_job", "process_job", "run_job"]
broker = RedisBroker(url=get_settings().redis_url)  # type: ignore[no-untyped-call]
dramatiq.set_broker(broker)


async def run_job(job_id: str) -> None:
    from backend.app.database.store import MongoStore

    config = get_settings()
    store = MongoStore(config.mongodb_uri, config.mongodb_database)
    try:
        await store.initialize()
        await execute_job(store, job_id, config)
    finally:
        await store.close()


@dramatiq.actor(
    broker=broker,
    queue_name="wolf-capital",
    max_retries=3,
    min_backoff=1_000,
    max_backoff=60_000,
    time_limit=330_000,
)
def process_job(job_id: str) -> None:
    asyncio.run(run_job(job_id))
