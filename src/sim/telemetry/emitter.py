"""Periodic counter-sampling emitter.

Per `docs_netgraph/03-transport_contracts.md` "Sim → Ingest: counter samples".
Wakes every N seconds, steps every device's drift, batches the resulting
samples, and hands them to a sink callback (Iter 1 logs to disk; Iter 3 wires
the HTTP POST to `/ingest/telemetry`).

Syslog + SNMP trap + gNMI emitters fire only on fault events (Iter 2). The
gNMI server (Iter 1.11b) exposes the same counters via OpenConfig paths but
that lands once pygnmi server scaffolding stabilises.
"""

from __future__ import annotations

import asyncio
import contextlib as _contextlib
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field

from src.sim.device_registry import Device, get_registry
from src.sim.telemetry.counters import step_all


@dataclass(frozen=True, slots=True)
class CounterSample:
    """One (device, metric, value, ts) reading destined for Ingest."""

    device: str
    metric: str
    value: float
    ts_iso: str
    labels: dict[str, str] = field(default_factory=dict)


Sink = Callable[[list[CounterSample]], Awaitable[None]]


@dataclass(slots=True)
class EmitterStats:
    """Process-local emission counters; exposed via Prometheus in Iter 1.14."""

    ticks: int = 0
    samples_total: int = 0
    last_tick_at: float = 0.0


def _iso(ts: float) -> str:
    import datetime as dt

    return dt.datetime.fromtimestamp(ts, tz=dt.UTC).isoformat()


def collect_samples(devices: Iterable[Device], *, now_s: float) -> list[CounterSample]:
    """Return one CounterSample per (device, counter) snapshot."""
    iso = _iso(now_s)
    out: list[CounterSample] = []
    for d in devices:
        for name, value in d.counters.items():
            out.append(
                CounterSample(
                    device=d.hostname, metric=name, value=value, ts_iso=iso,
                    labels={"role": d.role, "vendor": d.vendor, "site": d.site_id},
                )
            )
    return out


class TelemetryEmitter:
    """Async loop driving counter drift + sample emission."""

    def __init__(
        self,
        *,
        interval_sec: float = 10.0,
        sink: Sink | None = None,
    ) -> None:
        self.interval_sec = interval_sec
        self.sink = sink
        self.stats = EmitterStats()
        self._task: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()

    async def start(self) -> None:
        if self._task is not None:
            return
        self._stop.clear()
        self._task = asyncio.create_task(self._run(), name="telemetry-emitter")

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            with _suppress():
                await asyncio.wait_for(self._task, timeout=5.0)
            self._task = None

    async def _run(self) -> None:
        registry = get_registry()
        while not self._stop.is_set():
            now = time.time()
            # Hold the registry lock for the full step+collect window so that
            # concurrent HTTP threads reading device.counters via public_view
            # don't see a partially-stepped state.
            with registry._lock:
                devices = list(registry._devices.values())
                step_all(devices, now_s=now)
            samples = collect_samples(devices, now_s=now)
            self.stats.ticks += 1
            self.stats.samples_total += len(samples)
            self.stats.last_tick_at = now
            if self.sink is not None:
                try:
                    await self.sink(samples)
                except Exception:  # pragma: no cover — sink failure is non-fatal
                    pass
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.interval_sec)
            except TimeoutError:
                continue


def _suppress() -> _contextlib.AbstractContextManager[None]:
    """Context manager that swallows expected awaits."""
    return _contextlib.suppress(asyncio.CancelledError, TimeoutError)


__all__ = ["CounterSample", "EmitterStats", "Sink", "TelemetryEmitter", "collect_samples"]
