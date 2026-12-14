import asyncio
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from dramatiq.brokers.stub import StubBroker
from dramatiq.worker import Worker

from backend.app.jobs import worker
from backend.app.jobs.scheduler import schedule_definitions
from backend.app.jobs.service import QueueUnavailable, enqueue_job
from backend.tests.test_migration import MemoryStore


def workflow_module(monkeypatch: pytest.MonkeyPatch, operation: AsyncMock) -> None:
    module = ModuleType("backend.app.services.workflows")
    module.run_workflow = operation  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, module.__name__, module)


def test_stub_broker_runs_job_once_and_retains_history(monkeypatch: pytest.MonkeyPatch) -> None:
    store = MemoryStore()
    operation = AsyncMock(return_value={"updated": 3})
    workflow_module(monkeypatch, operation)
    broker = StubBroker()
    monkeypatch.setattr(worker.process_job, "broker", broker)
    broker.declare_actor(worker.process_job)

    async def run(job_id: str) -> None:
        await worker.execute_job(store, job_id, SimpleNamespace())  # type: ignore[arg-type]

    monkeypatch.setattr(worker, "run_job", run)
    document = asyncio.run(enqueue_job(store, "prices", {"asset_id": "msft"}, "same"))  # type: ignore[arg-type]
    worker_thread = Worker(broker, worker_threads=1, worker_timeout=50)
    worker_thread.start()
    try:
        broker.join("wolf-capital", timeout=5000, fail_fast=True)
        saved = asyncio.run(store.get("job_executions", document["id"]))
        assert saved is not None and saved["status"] == "completed"
        assert saved["attempts"] == 1 and saved["result"] == {"updated": 3}
        worker.process_job.send(document["id"])
        broker.join("wolf-capital", timeout=5000, fail_fast=True)
        assert operation.await_count == 1
    finally:
        worker_thread.stop()
        broker.close()


def test_job_failure_is_safe_and_retry_records_attempts(monkeypatch: pytest.MonkeyPatch) -> None:
    store = MemoryStore()
    operation = AsyncMock(side_effect=ValueError("sensitive-provider-password"))
    workflow_module(monkeypatch, operation)
    document = {"kind": "prices", "payload": {}, "status": "queued", "attempts": 0}
    asyncio.run(store.put("job_executions", "test", document))
    for attempt in (1, 2):
        with pytest.raises(RuntimeError, match="Background workflow failed"):
            asyncio.run(worker.execute_job(store, "test", SimpleNamespace()))  # type: ignore[arg-type]
        saved = asyncio.run(store.get("job_executions", "test"))
        assert saved is not None and saved["status"] == "failed"
        assert saved["attempts"] == attempt and saved["error"] == "ValueError"
        assert "sensitive" not in str(saved)


def test_broker_failure_leaves_durable_job_for_safe_redispatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = MemoryStore()
    monkeypatch.setattr(
        worker.process_job, "send", lambda *args: (_ for _ in ()).throw(ConnectionError())
    )
    with pytest.raises(QueueUnavailable):
        asyncio.run(enqueue_job(store, "prices", {}, "outage"))  # type: ignore[arg-type]
    assert len(store.documents) == 1
    assert next(iter(store.documents.values()))["status"] == "queued"


def test_conflicting_idempotency_key_does_not_replace_original(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = MemoryStore()
    monkeypatch.setattr(worker.process_job, "send", lambda *args: None)
    asyncio.run(enqueue_job(store, "research", {"asset_id": "msft"}, "report"))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="different payload"):
        asyncio.run(enqueue_job(store, "research", {"asset_id": "nvda"}, "report"))  # type: ignore[arg-type]


def test_existing_execution_lease_blocks_duplicate_work(monkeypatch: pytest.MonkeyPatch) -> None:
    store = MemoryStore()
    operation = AsyncMock()
    workflow_module(monkeypatch, operation)
    asyncio.run(store.put("job_executions", "id", {"status": "queued"}))
    asyncio.run(store.acquire_lease("job:id", "someone-else", 900))
    assert asyncio.run(worker.execute_job(store, "id", SimpleNamespace())) is None  # type: ignore[arg-type]
    operation.assert_not_awaited()


def test_schedule_roles_and_crons_are_configurable() -> None:
    config = SimpleNamespace(
        schedule_daily="1 2 * * *",
        schedule_screening="31 2 * * *",
        schedule_radar="1 3 * * *",
        schedule_weekly="2 3 * * sun",
        schedule_monthly="3 4 1 * *",
    )
    definitions = dict(schedule_definitions(config))
    assert definitions["prices"] == config.schedule_daily
    assert definitions["fx"] == config.schedule_daily
    assert definitions["screening"] == config.schedule_screening
    assert definitions["radar"] == config.schedule_radar
    assert definitions["fundamentals"] == config.schedule_weekly
    assert definitions["monthly"] == config.schedule_monthly
    assert "research" not in definitions
