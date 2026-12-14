"""Shared job submission for API routes: durable record first, then the configured backend."""

import logging
from typing import Any

from fastapi import BackgroundTasks, HTTPException, Request

from backend.app.core.serialization import public
from backend.app.database.store import Store
from backend.app.jobs.runner import execute_job
from backend.app.jobs.service import QueueUnavailable, enqueue_job

logger = logging.getLogger(__name__)


async def run_inline(store: Store, job_id: str, config: Any) -> None:
    try:
        await execute_job(store, job_id, config)
    except RuntimeError:
        # Failure is already recorded on the durable job document.
        logger.warning("inline_job_failed", extra={"job_id": job_id})


async def submit(
    request: Request,
    store: Store,
    background: BackgroundTasks,
    kind: str,
    payload: dict[str, Any],
    idempotency_key: str,
) -> Any:
    config = request.app.state.settings
    inline = config.job_backend == "inline"
    try:
        record = await enqueue_job(store, kind, payload, idempotency_key, dispatch=not inline)
    except QueueUnavailable as exc:
        raise HTTPException(
            503, "Job was saved but Redis is unavailable; retry with the same idempotency key."
        ) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if inline and record["status"] in {"queued", "failed"}:
        background.add_task(run_inline, store, record["id"], config)
    return public(record)
