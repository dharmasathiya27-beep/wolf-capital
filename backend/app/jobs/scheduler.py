"""Run exactly one dedicated APScheduler process guarded by a Redis lease."""

import asyncio
import logging
import threading
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from apscheduler.schedulers.blocking import BlockingScheduler  # type: ignore[import-untyped]
from apscheduler.triggers.cron import CronTrigger  # type: ignore[import-untyped]
from redis import Redis
from redis.exceptions import LockError

from backend.app.core.config import get_settings
from backend.app.jobs.service import enqueue_job

logger = logging.getLogger(__name__)


def schedule_definitions(config: Any) -> list[tuple[str, str]]:
    # Stages are staggered (prices → screening → radar); each reads stored upstream output.
    return [
        ("fx", config.schedule_daily),
        ("prices", config.schedule_daily),
        ("indicators", config.schedule_screening),
        ("screening", config.schedule_screening),
        ("radar", config.schedule_radar),
        ("news", config.schedule_daily),
        ("universe", config.schedule_weekly),
        ("fundamentals", config.schedule_weekly),
        ("portfolio", config.schedule_monthly),
        ("monthly", config.schedule_monthly),
    ]


async def enqueue_scheduled(kind: str, scheduled_minute: str) -> None:
    from backend.app.database.store import MongoStore

    config = get_settings()
    store = MongoStore(config.mongodb_uri, config.mongodb_database)
    try:
        await store.initialize()
        await enqueue_job(store, kind, {}, f"schedule:{kind}:{scheduled_minute}")
    finally:
        await store.close()


def main() -> None:
    config = get_settings()
    redis = Redis.from_url(config.redis_url, socket_timeout=5, socket_connect_timeout=5)
    lease = redis.lock("wolf-capital:scheduler", timeout=60, blocking_timeout=0, thread_local=False)
    if not lease.acquire(blocking=False, token=uuid4().hex):
        raise SystemExit("A scheduler already owns the lease; no duplicate scheduler started")
    scheduler = BlockingScheduler(timezone=config.scheduler_timezone)
    stopped = threading.Event()

    def tick(kind: str) -> None:
        if not lease.owned():
            raise RuntimeError("Scheduler lease lost; dispatch stopped")
        minute = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M")
        asyncio.run(enqueue_scheduled(kind, minute))

    def renew() -> None:
        while not stopped.wait(20):
            try:
                lease.extend(60, replace_ttl=True)
            except Exception:
                logger.error("scheduler_lease_lost")
                if scheduler.running:
                    scheduler.shutdown(wait=False)
                return

    for kind, cron in schedule_definitions(config):
        scheduler.add_job(
            tick,
            CronTrigger.from_crontab(cron, timezone=config.scheduler_timezone),
            args=[kind],
            id=kind,
            coalesce=True,
            max_instances=1,
            misfire_grace_time=300,
        )
    heartbeat = threading.Thread(target=renew, name="scheduler-lease", daemon=True)
    heartbeat.start()
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        if scheduler.running:
            scheduler.shutdown(wait=False)
    finally:
        stopped.set()
        heartbeat.join(timeout=6)
        try:
            lease.release()
        except LockError:
            pass
        redis.close()


if __name__ == "__main__":
    main()
