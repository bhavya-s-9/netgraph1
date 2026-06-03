"""Historian backend selector — Iter 4 deep-gap C (2026-06-01).

Two backends share the same trio of methods so the pipeline doesn't care
which one is active:

  - ``add_telemetry(sample)``       — single sample
  - ``add_telemetry_batch(samples)``— optional bulk path
  - ``telemetry_for(device, metric, *, limit)``

The active backend is chosen by ``settings.telemetry_backend``
(``memory`` or ``postgres``). The in-memory store is the test-time
default; production swaps to PG via ``INGEST_TELEMETRY_BACKEND``.

This indirection exists so the Iter 3 placeholder (deque inside
``InMemoryStore``) can be retired without touching every call site.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol

from src.common.config import settings
from src.ingest.store import InMemoryStore, TelemetrySample, get_store


class TelemetryBackend(Protocol):
    def add_telemetry(self, sample: TelemetrySample) -> None: ...
    def telemetry_for(
        self, device: str, metric: str, *, limit: int = 1024,
    ) -> list[TelemetrySample]: ...


class _MemoryBackend:
    """Thin adapter so InMemoryStore's bound methods satisfy
    ``TelemetryBackend`` + add the ``_batch`` shortcut."""

    def __init__(self, store: InMemoryStore) -> None:
        self._store = store

    def add_telemetry(self, sample: TelemetrySample) -> None:
        self._store.add_telemetry(sample)

    def add_telemetry_batch(self, samples: Iterable[TelemetrySample]) -> int:
        n = 0
        for s in samples:
            self._store.add_telemetry(s)
            n += 1
        return n

    def telemetry_for(
        self, device: str, metric: str, *, limit: int = 1024,
    ) -> list[TelemetrySample]:
        return self._store.telemetry_for(device, metric, limit=limit)


def get_backend() -> TelemetryBackend:
    """Resolve the active telemetry backend per ``settings.telemetry_backend``.

    Imported lazily so a test that monkey-patches the setting before any
    request hits the pipeline still picks up the override.
    """
    if settings.telemetry_backend == "postgres":
        # Lazy import — psycopg + a live Postgres aren't required when
        # the memory backend is active (the common test path).
        from src.ingest.telemetry_pg import get_pg_telemetry_store

        return get_pg_telemetry_store()
    return _MemoryBackend(get_store())


__all__ = ["TelemetryBackend", "get_backend"]
