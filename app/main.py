"""SDL Experiment Queue API — FastAPI service simulating an SDL experiment scheduler."""
from __future__ import annotations

import asyncio
import random
import time
import uuid
from contextlib import asynccontextmanager
from enum import Enum
from typing import Any

import structlog
from fastapi import FastAPI, HTTPException, Query
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from pydantic import BaseModel, Field
from starlette.responses import Response

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
structlog.configure(
    processors=[
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.JSONRenderer(),
    ]
)
logger = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# Prometheus metrics
# ---------------------------------------------------------------------------
QUEUE_DEPTH = Gauge("queue_depth", "Current number of experiments waiting in queue")
EXPERIMENTS_TOTAL = Counter(
    "experiments_total",
    "Total experiments submitted",
    labelnames=["status"],
)
PROCESSING_DURATION = Histogram(
    "processing_duration_seconds",
    "Time spent processing an experiment",
    buckets=[0.5, 1.0, 1.5, 2.0, 3.0, 5.0, 10.0],
)
ACTIVE_WORKERS = Gauge("active_workers", "Number of worker coroutines currently busy")

# ---------------------------------------------------------------------------
# Domain models
# ---------------------------------------------------------------------------


class ExperimentStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class ExperimentSubmit(BaseModel):
    job_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    parameters: dict[str, Any] = Field(default_factory=dict)
    priority: int = Field(default=5, ge=1, le=10)


class ExperimentRecord(BaseModel):
    job_id: str
    parameters: dict[str, Any]
    priority: int
    status: ExperimentStatus
    submitted_at: float
    started_at: float | None = None
    completed_at: float | None = None
    result: dict[str, Any] | None = None
    error: str | None = None

    @property
    def wait_time(self) -> float | None:
        if self.started_at is not None:
            return self.started_at - self.submitted_at
        return None

    @property
    def processing_time(self) -> float | None:
        if self.started_at is not None and self.completed_at is not None:
            return self.completed_at - self.started_at
        return None


# ---------------------------------------------------------------------------
# In-memory state
# ---------------------------------------------------------------------------


class ExperimentStore:
    """Thread-safe in-memory store for experiments."""

    def __init__(self, max_queue_size: int = 500) -> None:
        self.max_queue_size = max_queue_size
        self._records: dict[str, ExperimentRecord] = {}
        self._queue: asyncio.PriorityQueue[tuple[int, float, str]] = asyncio.PriorityQueue()
        self._lock = asyncio.Lock()
        self._processing_rates: list[float] = []  # timestamps of completions

    async def submit(self, experiment: ExperimentSubmit) -> ExperimentRecord:
        async with self._lock:
            if self._queue.qsize() >= self.max_queue_size:
                raise ValueError(f"Queue full (max {self.max_queue_size})")
            if experiment.job_id in self._records:
                raise ValueError(f"job_id {experiment.job_id!r} already exists")

            record = ExperimentRecord(
                job_id=experiment.job_id,
                parameters=experiment.parameters,
                priority=experiment.priority,
                status=ExperimentStatus.PENDING,
                submitted_at=time.time(),
            )
            self._records[experiment.job_id] = record
            # Lower priority number = higher urgency (PriorityQueue is min-heap)
            # Negate so that priority=10 comes first; use submitted_at as tiebreaker
            await self._queue.put((-experiment.priority, record.submitted_at, experiment.job_id))

        QUEUE_DEPTH.set(self._queue.qsize())
        EXPERIMENTS_TOTAL.labels(status="submitted").inc()
        logger.info("experiment_submitted", job_id=experiment.job_id, priority=experiment.priority)
        return record

    async def get(self, job_id: str) -> ExperimentRecord | None:
        return self._records.get(job_id)

    async def list_all(self, status: ExperimentStatus | None = None) -> list[ExperimentRecord]:
        records = list(self._records.values())
        if status is not None:
            records = [r for r in records if r.status == status]
        return sorted(records, key=lambda r: r.submitted_at, reverse=True)

    async def queue_stats(self) -> dict[str, Any]:
        now = time.time()
        # Purge old completion timestamps (keep last 60s for rate calculation)
        self._processing_rates = [t for t in self._processing_rates if now - t < 60]
        rate = len(self._processing_rates) / 60.0

        pending = [r for r in self._records.values() if r.status == ExperimentStatus.PENDING]
        wait_times = [
            r.wait_time
            for r in self._records.values()
            if r.wait_time is not None
        ]
        avg_wait = sum(wait_times) / len(wait_times) if wait_times else 0.0

        status_counts: dict[str, int] = {}
        for r in self._records.values():
            status_counts[r.status.value] = status_counts.get(r.status.value, 0) + 1

        return {
            "queue_depth": self._queue.qsize(),
            "pending_count": len(pending),
            "processing_rate_per_second": round(rate, 4),
            "avg_wait_time_seconds": round(avg_wait, 3),
            "status_counts": status_counts,
            "total_experiments": len(self._records),
        }

    async def _dequeue(self) -> str:
        _, _, job_id = await self._queue.get()
        QUEUE_DEPTH.set(self._queue.qsize())
        return job_id

    async def _mark_running(self, job_id: str) -> None:
        async with self._lock:
            record = self._records[job_id]
            record.status = ExperimentStatus.RUNNING
            record.started_at = time.time()

    async def _mark_completed(self, job_id: str, result: dict[str, Any]) -> None:
        now = time.time()
        async with self._lock:
            record = self._records[job_id]
            record.status = ExperimentStatus.COMPLETED
            record.completed_at = now
            record.result = result
            self._processing_rates.append(now)
        EXPERIMENTS_TOTAL.labels(status="completed").inc()

    async def _mark_failed(self, job_id: str, error: str) -> None:
        async with self._lock:
            record = self._records[job_id]
            record.status = ExperimentStatus.FAILED
            record.completed_at = time.time()
            record.error = error
        EXPERIMENTS_TOTAL.labels(status="failed").inc()

    def queue_task_done(self) -> None:
        self._queue.task_done()


# ---------------------------------------------------------------------------
# Background worker
# ---------------------------------------------------------------------------

store = ExperimentStore()
_worker_tasks: list[asyncio.Task[None]] = []


async def _process_experiment(job_id: str) -> None:
    """Simulate running an SDL experiment on a physical instrument."""
    start = time.time()
    try:
        await store._mark_running(job_id)
        logger.info("experiment_started", job_id=job_id)

        # Simulate instrument execution (1–5 seconds)
        duration = random.uniform(1.0, 5.0)
        await asyncio.sleep(duration)

        # Simulate occasional failures (~5%)
        if random.random() < 0.05:
            raise RuntimeError("Instrument timeout — sensor read failed")

        result = {
            "yield": round(random.uniform(0.1, 1.0), 4),
            "purity": round(random.uniform(0.8, 1.0), 4),
            "duration_seconds": round(duration, 3),
        }
        await store._mark_completed(job_id, result)
        elapsed = time.time() - start
        PROCESSING_DURATION.observe(elapsed)
        logger.info("experiment_completed", job_id=job_id, duration=elapsed, result=result)

    except Exception as exc:  # noqa: BLE001
        await store._mark_failed(job_id, str(exc))
        logger.error("experiment_failed", job_id=job_id, error=str(exc))
    finally:
        store.queue_task_done()


async def worker_loop(worker_id: int, concurrency: int = 3) -> None:
    """Drain the experiment queue with bounded concurrency."""
    semaphore = asyncio.Semaphore(concurrency)
    logger.info("worker_started", worker_id=worker_id)

    while True:
        job_id = await store._dequeue()
        await semaphore.acquire()
        ACTIVE_WORKERS.inc()

        async def _run(jid: str) -> None:
            try:
                await _process_experiment(jid)
            finally:
                semaphore.release()
                ACTIVE_WORKERS.dec()

        asyncio.create_task(_run(job_id))


# ---------------------------------------------------------------------------
# App lifecycle
# ---------------------------------------------------------------------------

NUM_WORKERS = 2


@asynccontextmanager
async def lifespan(app: FastAPI):  # type: ignore[type-arg]
    logger.info("startup", workers=NUM_WORKERS)
    for i in range(NUM_WORKERS):
        task = asyncio.create_task(worker_loop(i))
        _worker_tasks.append(task)
    yield
    for task in _worker_tasks:
        task.cancel()
    logger.info("shutdown")


app = FastAPI(
    title="SDL Experiment Queue API",
    description=(
        "Autonomous experiment scheduler for Self-Driving Lab (SDL) workflows. "
        "Demonstrates async queue management and Kubernetes horizontal scaling."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@app.post("/experiments", response_model=ExperimentRecord, status_code=201)
async def submit_experiment(body: ExperimentSubmit) -> ExperimentRecord:
    """Submit a new experiment to the SDL queue."""
    try:
        record = await store.submit(body)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return record


@app.get("/experiments/{job_id}", response_model=ExperimentRecord)
async def get_experiment(job_id: str) -> ExperimentRecord:
    """Retrieve the current status of a single experiment."""
    record = await store.get(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"job_id {job_id!r} not found")
    return record


@app.get("/experiments", response_model=list[ExperimentRecord])
async def list_experiments(
    status: ExperimentStatus | None = Query(default=None, description="Filter by status"),
) -> list[ExperimentRecord]:
    """List all experiments, optionally filtered by status."""
    return await store.list_all(status)


@app.get("/queue/stats")
async def queue_stats() -> dict[str, Any]:
    """Return queue depth, processing rate, and average wait time."""
    return await store.queue_stats()


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness probe endpoint."""
    return {"status": "ok"}


@app.get("/ready")
async def ready() -> dict[str, str]:
    """Readiness probe endpoint."""
    # Workers must be running to accept traffic
    alive = [t for t in _worker_tasks if not t.done()]
    if not alive:
        raise HTTPException(status_code=503, detail="No active workers")
    return {"status": "ready", "workers": str(len(alive))}


@app.get("/metrics")
async def metrics() -> Response:
    """Prometheus metrics endpoint."""
    data = generate_latest()
    return Response(content=data, media_type=CONTENT_TYPE_LATEST)
