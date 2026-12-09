"""
Tests for the deterministic engine worker pool (Phase C).

These tests run in-process with an in-memory SQLite DB — no live Ollama,
no filesystem access.
"""
import asyncio
import os

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./test_workers.db")

import pytest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy import select, event

import core.database as _db_module
from core.database import Base
from engine.workers.base import Worker, WorkerPool
from models.job import JobRecord, EngineJobStatus


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
async def db_engine(tmp_path):
    """In-memory SQLite engine per test."""
    # Import all models so SQLAlchemy's metadata knows all tables before create_all
    import models  # noqa: F401

    url = f"sqlite+aiosqlite:///{tmp_path}/jobs_test.db"
    engine = create_async_engine(url, future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
async def pool(db_engine, monkeypatch):
    """WorkerPool wired to the test DB, with fast polling."""
    session_factory = async_sessionmaker(db_engine, expire_on_commit=False, autoflush=False)

    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _test_db_context():
        async with session_factory() as session:
            async with session.begin():
                yield session

    # Patch every module that imports get_db_context from core.database
    import engine.workers.base as _base_mod
    monkeypatch.setattr(_base_mod, "get_db_context", _test_db_context)
    monkeypatch.setattr(_db_module, "get_db_context", _test_db_context)

    # Fast poll so retry tests complete in <3s instead of >10s
    p = WorkerPool(concurrency=1, poll_interval=0.05, retry_backoff_s=0)
    yield p
    if p.is_running():
        await p.stop()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class EchoWorker(Worker):
    """Returns the payload as the result."""
    job_type = "echo"

    async def run(self, payload: dict) -> dict:
        return {"echoed": payload.get("value", "nothing")}


class FailOnceWorker(Worker):
    """Fails the first call, succeeds on the second (simulates transient error)."""
    job_type = "fail_once"
    _calls = 0

    async def run(self, payload: dict) -> dict:
        FailOnceWorker._calls += 1
        if FailOnceWorker._calls == 1:
            raise RuntimeError("transient error")
        return {"ok": True}


class AlwaysFailWorker(Worker):
    """Always raises — exercises max_retries exhaustion."""
    job_type = "always_fail"

    async def run(self, payload: dict) -> dict:
        raise ValueError("permanent failure")


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestWorkerPool:

    @pytest.mark.asyncio
    async def test_job_completes(self, pool):
        """Happy-path: submitted job transitions queued → running → completed."""
        pool.register(EchoWorker())
        await pool.start()

        job_id = await pool.submit("echo", {"value": "hello"})

        # Give the pool time to process
        for _ in range(50):
            await asyncio.sleep(0.05)
            async with _db_module.get_db_context() as db:
                rec = (await db.execute(
                    select(JobRecord).where(JobRecord.id == job_id)
                )).scalar_one_or_none()
            if rec and rec.status == EngineJobStatus.COMPLETED.value:
                break

        assert rec is not None
        assert rec.status == EngineJobStatus.COMPLETED.value
        assert rec.result == {"echoed": "hello"}
        assert rec.completed_at is not None

    @pytest.mark.asyncio
    async def test_retry_on_transient_error(self, pool, monkeypatch):
        """Job retries on failure and succeeds on second attempt."""
        monkeypatch.setattr("core.config.settings.WORKER_RETRY_BACKOFF_S", 0)
        FailOnceWorker._calls = 0
        pool.register(FailOnceWorker())
        await pool.start()

        job_id = await pool.submit("fail_once", {})

        # Wait up to 15s for COMPLETED; a 0-backoff retry with 1s poll
        # timeout needs ~2 × 1s poll cycles to pick up the re-queued job.
        for _ in range(300):
            await asyncio.sleep(0.05)
            async with _db_module.get_db_context() as db:
                rec = (await db.execute(
                    select(JobRecord).where(JobRecord.id == job_id)
                )).scalar_one_or_none()
            if rec and rec.status == EngineJobStatus.COMPLETED.value:
                break

        assert rec.status == EngineJobStatus.COMPLETED.value
        assert rec.retries == 1

    @pytest.mark.asyncio
    async def test_max_retries_exhausted_marks_failed(self, pool, monkeypatch):
        """Job exceeding max_retries lands in FAILED with an error message."""
        monkeypatch.setattr("core.config.settings.WORKER_RETRY_BACKOFF_S", 0)
        pool.register(AlwaysFailWorker())
        await pool.start()

        job_id = await pool.submit("always_fail", {}, max_retries=2)

        # Wait up to 15s for FAILED; 3 attempts (1 + 2 retries) each
        # needing a 1s queue poll cycle = ~3s minimum.
        for _ in range(300):
            await asyncio.sleep(0.05)
            async with _db_module.get_db_context() as db:
                rec = (await db.execute(
                    select(JobRecord).where(JobRecord.id == job_id)
                )).scalar_one_or_none()
            if rec and rec.status == EngineJobStatus.FAILED.value:
                break

        assert rec.status == EngineJobStatus.FAILED.value
        assert rec.error is not None
        assert "permanent failure" in rec.error

    @pytest.mark.asyncio
    async def test_unregistered_job_type_raises(self, pool):
        """submit() raises immediately if no worker handles the job type."""
        pool.register(EchoWorker())
        await pool.start()

        with pytest.raises(ValueError, match="No worker registered"):
            await pool.submit("unknown_type", {})

    @pytest.mark.asyncio
    async def test_job_record_persisted_on_submit(self, pool):
        """A job record must exist in the DB as soon as submit() returns."""
        pool.register(EchoWorker())

        job_id = await pool.submit("echo", {"value": "persist-check"})

        async with _db_module.get_db_context() as db:
            rec = (await db.execute(
                select(JobRecord).where(JobRecord.id == job_id)
            )).scalar_one_or_none()

        assert rec is not None
        assert rec.type == "echo"
        assert rec.payload == {"value": "persist-check"}

    @pytest.mark.asyncio
    async def test_pool_stop_is_clean(self, pool):
        """stop() completes without error; pool reports not running."""
        pool.register(EchoWorker())
        await pool.start()
        assert pool.is_running()
        await pool.stop()
        assert not pool.is_running()
