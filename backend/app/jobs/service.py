"""Persist work before dispatch and retain a retryable execution history."""

import hashlib
import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from backend.app.database.store import Store

KINDS = frozenset(
    {
        "universe",
        "prices",
        "fundamentals",
        "indicators",
        "screening",
        "news",
        "portfolio",
        "research",
        "monthly",
        "fx",
        "plan",
        "radar",
        "backtest",
    }
)


class QueueUnavailable(RuntimeError):
    """The durable job exists, but broker dispatch must be retried."""


def job_identity(kind: str, payload: dict[str, Any], key: str) -> tuple[str, str]:
    if kind not in KINDS:
        raise ValueError("Unsupported background workflow")
    if not key or len(key) > 256:
        raise ValueError("An idempotency key of 1 to 256 characters is required")
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if len(encoded.encode()) > 32_768:
        raise ValueError("Job payload exceeds 32 KiB")
    identity = hashlib.sha256(f"{kind}:{key}".encode()).hexdigest()
    return identity, hashlib.sha256(encoded.encode()).hexdigest()


async def enqueue_job(
    store: "Store",
    kind: str,
    payload: dict[str, Any],
    idempotency_key: str,
    *,
    dispatch: bool = True,
) -> dict[str, Any]:
    """Persist the job; dispatch to Dramatiq unless the caller runs it inline."""
    job_id, payload_hash = job_identity(kind, payload, idempotency_key)
    now = datetime.now(UTC)
    document = {
        "id": job_id,
        "kind": kind,
        "payload": payload,
        "payload_hash": payload_hash,
        "idempotency_key": idempotency_key,
        "status": "queued",
        "attempts": 0,
        "created_at": now,
        "updated_at": now,
        "started_at": None,
        "completed_at": None,
        "result": None,
        "error": None,
    }
    await store.put("job_executions", job_id, document, if_absent=True)
    current = await store.get("job_executions", job_id)
    if current is None:
        raise RuntimeError("Could not persist background job")
    if current["payload_hash"] != payload_hash:
        raise ValueError("Idempotency key was already used with a different payload")
    if current["status"] in {"running", "completed", "cancelled"} or not dispatch:
        return current
    # Hold a separate lease: simultaneous requests may persist the same logical job.
    owner = f"dispatch:{id(current)}:{now.timestamp()}"
    if not await store.acquire_lease(f"dispatch:{job_id}", owner, 60):
        return current
    try:
        from backend.app.jobs.worker import process_job

        try:
            process_job.send(job_id)
        except Exception:
            raise QueueUnavailable(
                "Background broker unavailable; saved job can be dispatched again"
            ) from None
        # At-least-once dispatch is intentional. Only the leased worker changes the
        # durable execution status, so an enqueue acknowledgement cannot undo it.
        return await store.get("job_executions", job_id) or current
    finally:
        await store.release_lease(f"dispatch:{job_id}", owner)


async def cancel_job(store: "Store", job_id: str) -> dict[str, Any] | None:
    """Cancel a job that has not started. Running work finishes; its result is kept."""
    document = await store.get("job_executions", job_id)
    if document is None:
        return None
    if document["status"] in {"queued", "failed"}:
        now = datetime.now(UTC)
        document.update(status="cancelled", updated_at=now, completed_at=now)
        await store.put("job_executions", job_id, document)
    return document
