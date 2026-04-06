"""Unit tests for SDL Experiment Queue API."""
from __future__ import annotations

import asyncio
import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.main import ExperimentStatus, app, store


@pytest_asyncio.fixture(autouse=True)
async def reset_store() -> None:
    """Clear all state between tests."""
    store._records.clear()
    # Drain the priority queue
    while not store._queue.empty():
        try:
            store._queue.get_nowait()
            store._queue.task_done()
        except asyncio.QueueEmpty:
            break


@pytest_asyncio.fixture
async def client() -> AsyncClient:  # type: ignore[misc]
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac


# ---------------------------------------------------------------------------
# Health / readiness
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_health(client: AsyncClient) -> None:
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


# ---------------------------------------------------------------------------
# Submit experiment
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_submit_experiment_defaults(client: AsyncClient) -> None:
    resp = await client.post("/experiments", json={})
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == ExperimentStatus.PENDING
    assert data["priority"] == 5
    assert data["parameters"] == {}
    assert "job_id" in data
    assert data["submitted_at"] > 0


@pytest.mark.asyncio
async def test_submit_experiment_custom(client: AsyncClient) -> None:
    job_id = str(uuid.uuid4())
    payload = {
        "job_id": job_id,
        "parameters": {"temperature": 60.0, "solvent": "DMSO"},
        "priority": 9,
    }
    resp = await client.post("/experiments", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    assert data["job_id"] == job_id
    assert data["priority"] == 9
    assert data["parameters"]["solvent"] == "DMSO"


@pytest.mark.asyncio
async def test_submit_duplicate_job_id(client: AsyncClient) -> None:
    job_id = str(uuid.uuid4())
    await client.post("/experiments", json={"job_id": job_id})
    resp = await client.post("/experiments", json={"job_id": job_id})
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_submit_invalid_priority_too_low(client: AsyncClient) -> None:
    resp = await client.post("/experiments", json={"priority": 0})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_submit_invalid_priority_too_high(client: AsyncClient) -> None:
    resp = await client.post("/experiments", json={"priority": 11})
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Get experiment
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_experiment_exists(client: AsyncClient) -> None:
    submit = await client.post("/experiments", json={"priority": 7})
    job_id = submit.json()["job_id"]

    resp = await client.get(f"/experiments/{job_id}")
    assert resp.status_code == 200
    assert resp.json()["job_id"] == job_id


@pytest.mark.asyncio
async def test_get_experiment_not_found(client: AsyncClient) -> None:
    resp = await client.get(f"/experiments/{uuid.uuid4()}")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# List experiments
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_experiments_empty(client: AsyncClient) -> None:
    resp = await client.get("/experiments")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_list_experiments_all(client: AsyncClient) -> None:
    for _ in range(3):
        await client.post("/experiments", json={})
    resp = await client.get("/experiments")
    assert len(resp.json()) == 3


@pytest.mark.asyncio
async def test_list_experiments_filter_by_status(client: AsyncClient) -> None:
    for _ in range(2):
        await client.post("/experiments", json={})
    resp = await client.get("/experiments", params={"status": "pending"})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2
    assert all(r["status"] == "pending" for r in data)


@pytest.mark.asyncio
async def test_list_experiments_filter_no_match(client: AsyncClient) -> None:
    await client.post("/experiments", json={})
    resp = await client.get("/experiments", params={"status": "completed"})
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_list_experiments_invalid_status(client: AsyncClient) -> None:
    resp = await client.get("/experiments", params={"status": "nonexistent"})
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Queue stats
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_queue_stats_empty(client: AsyncClient) -> None:
    resp = await client.get("/queue/stats")
    assert resp.status_code == 200
    data = resp.json()
    assert data["queue_depth"] == 0
    assert data["total_experiments"] == 0
    assert data["processing_rate_per_second"] == 0.0


@pytest.mark.asyncio
async def test_queue_stats_after_submit(client: AsyncClient) -> None:
    for _ in range(5):
        await client.post("/experiments", json={})
    resp = await client.get("/queue/stats")
    data = resp.json()
    assert data["total_experiments"] == 5
    assert data["status_counts"].get("pending", 0) == 5


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_metrics_endpoint(client: AsyncClient) -> None:
    resp = await client.get("/metrics")
    assert resp.status_code == 200
    assert "queue_depth" in resp.text
    assert "experiments_total" in resp.text
    assert "processing_duration_seconds" in resp.text
    assert "active_workers" in resp.text
