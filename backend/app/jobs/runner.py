"""Execute one durable job record under a lease. Shared by Dramatiq and inline backends."""

import asyncio
import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import uuid4

if TYPE_CHECKING:
    from backend.app.database.store import Store

logger = logging.getLogger(__name__)


async def execute_job(store: "Store", job_id: str, config: Any) -> dict[str, Any] | None:
    owner = uuid4().hex
    lease_key = f"job:{job_id}"
    if not await store.acquire_lease(lease_key, owner, 900):
        return None
    try:
        document = await store.get("job_executions", job_id)
        if document is None or document["status"] in {"completed", "cancelled"}:
            return document
        attempt = int(document.get("attempts", 0)) + 1
        document.update(
            status="running",
            attempts=attempt,
            started_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
            error=None,
        )
        await store.put("job_executions", job_id, document)
        try:
            from backend.app.services.workflows import run_workflow

            result = await asyncio.wait_for(
                run_workflow(document["kind"], document["payload"], store, config),
                timeout=300,
            )
        except Exception as exc:
            # Exception messages can contain provider bodies or credentials; retain only type.
            document.update(
                status="failed",
                error=type(exc).__name__,
                updated_at=datetime.now(UTC),
                completed_at=None,
            )
            await store.put("job_executions", job_id, document)
            logger.warning(
                "background_job_failed", extra={"job_id": job_id, "error_type": type(exc).__name__}
            )
            raise RuntimeError(
                "Background workflow failed; inspect safe execution history"
            ) from None
        document.update(
            status="completed",
            result=result,
            completed_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
            error=None,
        )
        await store.put("job_executions", job_id, document)
        return document
    finally:
        await store.release_lease(lease_key, owner)
