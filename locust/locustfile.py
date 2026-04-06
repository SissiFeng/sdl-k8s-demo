"""Locust load test for SDL Experiment Queue API.

Traffic mix:
  70% — submit experiment
  20% — check experiment status
  10% — check queue stats
"""
from __future__ import annotations

import random
import uuid
from collections import deque
from typing import ClassVar

from locust import HttpUser, between, task


class SDLQueueUser(HttpUser):
    """Simulates a researcher or automation script interacting with the SDL queue."""

    wait_time = between(0.1, 0.5)
    # Shared pool of submitted job IDs across all users (thread-safe append/pop)
    _job_pool: ClassVar[deque[str]] = deque(maxlen=1000)

    @task(7)
    def submit_experiment(self) -> None:
        """Submit a new SDL experiment."""
        payload = {
            "job_id": str(uuid.uuid4()),
            "parameters": {
                "temperature": round(random.uniform(20.0, 80.0), 2),
                "concentration": round(random.uniform(0.01, 1.0), 4),
                "solvent": random.choice(["DMSO", "water", "ethanol", "acetonitrile"]),
                "reaction_time_s": random.randint(30, 600),
            },
            "priority": random.randint(1, 10),
        }
        with self.client.post(
            "/experiments",
            json=payload,
            catch_response=True,
        ) as resp:
            if resp.status_code == 201:
                data = resp.json()
                SDLQueueUser._job_pool.append(data["job_id"])
                resp.success()
            elif resp.status_code == 409:
                # Queue full or duplicate — not a failure for load testing
                resp.success()
            else:
                resp.failure(f"Unexpected status {resp.status_code}")

    @task(2)
    def check_experiment_status(self) -> None:
        """Poll the status of a previously submitted experiment."""
        if not SDLQueueUser._job_pool:
            # No experiments yet — submit one instead
            self.submit_experiment()
            return

        job_id = random.choice(SDLQueueUser._job_pool)
        with self.client.get(
            f"/experiments/{job_id}",
            name="/experiments/[job_id]",
            catch_response=True,
        ) as resp:
            if resp.status_code in (200, 404):
                resp.success()
            else:
                resp.failure(f"Unexpected status {resp.status_code}")

    @task(1)
    def check_queue_stats(self) -> None:
        """Check queue depth and processing metrics."""
        with self.client.get("/queue/stats", catch_response=True) as resp:
            if resp.status_code == 200:
                resp.success()
            else:
                resp.failure(f"Unexpected status {resp.status_code}")

    def on_start(self) -> None:
        """Verify the service is healthy before starting."""
        self.client.get("/health")
