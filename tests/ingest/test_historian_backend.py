"""Historian backend selector — Iter 4 deep-gap C (2026-06-01).

The pipeline + /historian routes call `get_backend()`; this test pins
the selection logic without requiring a live Postgres. Memory backend
is the default; postgres backend is opted-in via settings.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from src.ingest.historian_backend import _MemoryBackend, get_backend
from src.ingest.store import TelemetrySample, get_store, reset_store


@pytest.fixture(autouse=True)
def _reset() -> None:
    reset_store()
    yield
    reset_store()


@pytest.mark.fast
def test_memory_backend_is_default() -> None:
    backend = get_backend()
    assert isinstance(backend, _MemoryBackend)


@pytest.mark.fast
def test_memory_backend_round_trips_samples() -> None:
    backend = get_backend()
    sample = TelemetrySample(
        device="PE-FRA-03",
        metric_name="cpu_pct",
        metric_value=42.0,
        recorded_at=datetime(2026, 6, 1, 10, 0, tzinfo=UTC),
    )
    backend.add_telemetry(sample)
    out = backend.telemetry_for("PE-FRA-03", "cpu_pct", limit=10)
    assert len(out) == 1
    assert out[0].metric_value == 42.0
    # Memory backend shares the InMemoryStore — the sample lives in
    # `get_store()` too.
    assert len(get_store().telemetry_for("PE-FRA-03", "cpu_pct")) == 1


@pytest.mark.fast
def test_postgres_backend_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """When telemetry_backend == "postgres", `get_backend()` returns the
    PG store. We monkeypatch the factory so the test doesn't require a
    live Postgres."""

    class _FakePg:
        def add_telemetry(self, sample: Any) -> None:
            self.last = sample

        def telemetry_for(
            self, device: str, metric: str, *, limit: int = 1024,
        ) -> list[Any]:
            return []

    fake = _FakePg()
    monkeypatch.setattr(
        "src.common.config.settings.telemetry_backend", "postgres"
    )
    monkeypatch.setattr(
        "src.ingest.telemetry_pg.get_pg_telemetry_store", lambda: fake
    )
    backend = get_backend()
    assert backend is fake


@pytest.mark.fast
def test_memory_backend_batch_helper() -> None:
    backend = get_backend()
    samples = [
        TelemetrySample(
            device="PE-FRA-03",
            metric_name="cpu_pct",
            metric_value=float(i),
            recorded_at=datetime(2026, 6, 1, 10, i, tzinfo=UTC),
        )
        for i in range(5)
    ]
    assert backend.add_telemetry_batch(samples) == 5
    out = backend.telemetry_for("PE-FRA-03", "cpu_pct", limit=10)
    assert len(out) == 5
