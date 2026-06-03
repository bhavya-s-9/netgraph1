"""Per-counter declaration + baseline drift simulator.

Per `docs_netgraph/01-counter_matrix.md`. Counters declared here drive:
- Drift updates on every sample tick (this file)
- gNMI streaming subscriptions (Iter 1.11)
- SNMP poll responses (Iter 1.11)
- Predictive agent slope detection (Iter 6)

Drift formula: mean-reverting random walk + daily seasonality + Gaussian noise.

    seasonal_target = baseline + daily_amplitude * sin(2π * t_sec / 86400 + phase)
    next = clip(prev + drift_pull * (seasonal_target - prev) + N(0, noise_std),
                min, max)

Faults override `next` with explicit step changes (Iter 2 — scenario engine).
"""

from __future__ import annotations

import math
import random
import time
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from src.sim.device_registry import Device
from src.sim.topology.roles import Role


@dataclass(frozen=True, slots=True)
class CounterSpec:
    """Declaration of one counter."""

    name: str
    unit: str
    baseline: float
    daily_amplitude: float
    noise_std: float
    min_val: float
    max_val: float
    drift_pull: float = 0.1
    role_applicable: tuple[Role, ...] | None = None    # None = all roles


# Universal counters — every device emits these.
UNIVERSAL_COUNTERS: Final[tuple[CounterSpec, ...]] = (
    CounterSpec("cpu_pct", "pct", 30.0, 15.0, 2.0, 0.0, 100.0),
    CounterSpec("mem_pct", "pct", 50.0, 5.0, 1.0, 0.0, 100.0),
    CounterSpec("temperature_c", "celsius", 38.0, 5.0, 0.5, 10.0, 80.0),
    CounterSpec("psu_voltage_v", "volt", 48.0, 0.5, 0.05, 40.0, 56.0),
    CounterSpec("fan_speed_rpm", "rpm", 4000.0, 300.0, 50.0, 0.0, 12000.0),
)

# Role-specific counter additions (subset of `01-counter_matrix.md`; iter 1
# carries the structural ones — fault-related counters layer on in Iter 2).
ROLE_COUNTERS: Final[dict[Role, tuple[CounterSpec, ...]]] = {
    "P": (
        CounterSpec("bgp_peer_count", "int", 30.0, 0.0, 0.0, 0.0, 200.0, drift_pull=0.0),
        CounterSpec("isis_adj_count", "int", 10.0, 0.0, 0.0, 0.0, 50.0, drift_pull=0.0),
        CounterSpec("mpls_lsp_count", "int", 200.0, 0.0, 0.0, 0.0, 5000.0, drift_pull=0.0),
        CounterSpec("route_count_ipv4", "int", 950000.0, 0.0, 100.0, 0.0, 2_000_000.0,
                    drift_pull=0.01),
    ),
    "PE": (
        CounterSpec("bgp_peer_count", "int", 20.0, 0.0, 0.0, 0.0, 100.0, drift_pull=0.0),
        CounterSpec("vpn_route_count", "int", 5000.0, 0.0, 100.0, 0.0, 100_000.0,
                    drift_pull=0.01),
    ),
    "AMF": (
        CounterSpec("registration_rate_per_sec", "count_per_sec", 50.0, 15.0, 5.0, 0.0, 1000.0),
        CounterSpec("n1_nas_reject_count", "count_per_sec", 0.0, 0.0, 0.05, 0.0, 1000.0),
    ),
    "SMF": (
        CounterSpec("pdu_session_count", "int", 10000.0, 1000.0, 50.0, 0.0, 1_000_000.0,
                    drift_pull=0.02),
    ),
    "UPF": (
        CounterSpec("bytes_in_per_sec", "bps", 10_000_000_000.0, 2_000_000_000.0,
                    500_000_000.0, 0.0, 1e12),
        CounterSpec("bytes_out_per_sec", "bps", 10_000_000_000.0, 2_000_000_000.0,
                    500_000_000.0, 0.0, 1e12),
    ),
    "NRF": (
        CounterSpec("registered_nf_count", "int", 50.0, 5.0, 1.0, 0.0, 1000.0, drift_pull=0.01),
        CounterSpec("lookup_rate_per_sec", "count_per_sec", 100.0, 30.0, 5.0, 0.0, 10_000.0),
    ),
}


def initial_counters_for(device: Device) -> dict[str, float]:
    """Seed `device.counters` at baseline ± small Gaussian noise."""
    rng = random.Random(hash(device.hostname) & 0xFFFFFFFF)
    out: dict[str, float] = {}
    for spec in _specs_for(device.role):
        seed = spec.baseline + rng.gauss(0, spec.noise_std)
        out[spec.name] = max(spec.min_val, min(spec.max_val, seed))
    return out


def _specs_for(role: Role) -> Iterable[CounterSpec]:
    yield from UNIVERSAL_COUNTERS
    yield from ROLE_COUNTERS.get(role, ())


def step(device: Device, *, now_s: float | None = None,
         rng: random.Random | None = None) -> dict[str, float]:
    """Advance counters one tick. Mutates `device.counters` and returns the new dict.

    `now_s` defaults to wall-clock; tests may pin a deterministic time.
    `rng` may be supplied for deterministic noise; otherwise a per-device RNG.
    """
    if now_s is None:
        now_s = time.time()
    if rng is None:
        rng = random.Random(hash((device.hostname, int(now_s))) & 0xFFFFFFFF)

    for spec in _specs_for(device.role):
        prev = device.counters.get(spec.name)
        if prev is None:
            prev = spec.baseline
        phase = (hash(device.hostname + spec.name) & 0xFFFF) / 0xFFFF * math.tau
        seasonal = spec.baseline + spec.daily_amplitude * math.sin(
            2 * math.pi * now_s / 86400.0 + phase
        )
        noise = rng.gauss(0.0, spec.noise_std) if spec.noise_std > 0 else 0.0
        nxt = prev + spec.drift_pull * (seasonal - prev) + noise
        device.counters[spec.name] = max(spec.min_val, min(spec.max_val, nxt))
    return device.counters


def bootstrap_all(devices: Iterable[Device]) -> None:
    """Seed counters on every device at baseline."""
    for d in devices:
        d.counters.update(initial_counters_for(d))


def step_all(devices: Iterable[Device], *, now_s: float | None = None) -> None:
    """Advance counters across the fleet."""
    if now_s is None:
        now_s = time.time()
    for d in devices:
        step(d, now_s=now_s)


__all__ = [
    "CounterSpec",
    "ROLE_COUNTERS",
    "UNIVERSAL_COUNTERS",
    "bootstrap_all",
    "initial_counters_for",
    "step",
    "step_all",
]
