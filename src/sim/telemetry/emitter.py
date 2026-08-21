"""Telemetry emitter — orchestrates counter sampling + Splunk event emission.

This is the continuous tick-loop the sim runs to keep Twin's live counters
flowing and to drip baseline drift events into the Splunk Adapter.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable

from src.sim.splunk_emitter import emit_baseline_drift
from src.sim.telemetry.counters import Sample, synthesize_one_link
from src.sim.topology.models import Topology


@dataclass(slots=True)
class TickResult:
    when: datetime
    counter_samples: int = 0
    splunk_events: int = 0
    affected_devices: list[str] = field(default_factory=list)


def tick(topology: Topology, seed: int, when: datetime | None = None) -> TickResult:
    """One simulation tick — sample counters for a slice of links + maybe emit."""
    moment = when or datetime.utcnow()
    rng = random.Random(seed + int(moment.timestamp()))
    result = TickResult(when=moment)

    # Sample a slice of data-plane links for current utilization.
    data_plane = [l for l in topology.links if l.link_role == "data_plane"]
    slice_size = min(50, len(data_plane))
    if slice_size:
        sampled_links = rng.sample(data_plane, slice_size)
        for link in sampled_links:
            link_id = link.link_id or f"{link.a}-{link.b}"
            # 1-hour sample, single point.
            samples = list(synthesize_one_link(
                link_id=link_id,
                role_a="P", role_b="P",
                seed=seed,
                start=moment.date(), end=moment.date(),
                samples_per_hour=1,
                base_latency_ms=link.latency_ms,
            ))
            result.counter_samples += len(samples)

    # Emit baseline drift events from a slice of devices. 200 devices per
    # tick @ 2 % drift rate ≈ 4 events every 5 s ≈ 48/minute — enough for
    # any given POP to appear in the recent-events window within a couple
    # of minutes.
    devices_slice = rng.sample(topology.devices, min(200, len(topology.devices)))
    for d in devices_slice:
        ev = emit_baseline_drift(d.hostname, d.role, seed=seed + int(moment.timestamp()))
        if ev is not None:
            result.splunk_events += 1
            result.affected_devices.append(d.hostname)
    return result


def run_for_n_ticks(
    topology: Topology, seed: int, n: int = 60, interval_seconds: float = 5.0,
) -> Iterable[TickResult]:
    """Yield N tick results — useful for unit tests + short-running demos."""
    from datetime import timedelta
    start = datetime.utcnow()
    for i in range(n):
        moment = start + timedelta(seconds=i * interval_seconds)
        yield tick(topology, seed, when=moment)


__all__ = ["TickResult", "run_for_n_ticks", "tick"]
