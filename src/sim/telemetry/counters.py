"""Counter drift + 180-day historical synthesis.

Per §0.5 of implementation plan. Realistic load patterns:
- Weekly cycle (low weekends)
- Daily cycle (peak 08:00–19:00 local)
- Holiday flat zones (Christmas / Aug EMEA)
- Industry-specific spikes (retail / banking / manufacturing / media / pharma)
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Final, Iterable, Iterator, Literal

from src.sim.topology.prng import PRNG

INDUSTRY_SPIKE: Final[dict[str, dict[str, float]]] = {
    "retail":        {"black_friday": 2.0, "back_to_school": 1.6, "boxing_day": 1.8},
    "banking":       {"month_end": 1.6, "quarter_end": 1.8},
    "manufacturing": {"shift_06": 1.3, "shift_14": 1.3, "shift_22": 1.3},
    "media":         {"prime_evening": 2.0, "sports_event": 2.5},
    "pharma":        {"clinical_report": 1.4},
}

CounterKind = Literal[
    "utilization_pct",
    "errors_per_min",
    "packets_per_sec",
    "cpu_pct",
    "memory_pct",
    "jitter_ms",
    "latency_ms",
    "loss_pct",
]


@dataclass(frozen=True, slots=True)
class Sample:
    when: datetime
    device_or_link_id: str
    counter: CounterKind
    value: float


def _weekday_factor(d: datetime) -> float:
    weekday = d.weekday()  # 0=Mon, 6=Sun
    if weekday >= 5:
        return 0.25  # weekend
    return 1.0


def _hour_factor(d: datetime) -> float:
    h = d.hour
    if 8 <= h <= 18:
        return 1.0
    if 6 <= h < 8 or 18 < h <= 21:
        return 0.6
    return 0.3


def _holiday_factor(d: datetime) -> float:
    if d.month == 12 and 22 <= d.day <= 31:
        return 0.4
    if d.month == 1 and d.day <= 5:
        return 0.4
    if d.month == 8:
        return 0.55  # EMEA August holiday
    return 1.0


def _base_utilization(rng: random.Random, role: str) -> float:
    base_map = {
        "P":         0.55,
        "RR":        0.20,
        "PE":        0.50,
        "CE":        0.35,
        "AGG_SW":    0.40,
        "MGMT_SW":   0.08,
        "FW_VNF":    0.45,
        "VCPE":      0.30,
        "SDWAN_HUB": 0.50,
        "SDWAN_EDGE":0.30,
        "LEAF":      0.45,
        "SPINE":     0.55,
    }
    base = base_map.get(role, 0.30)
    return max(0.05, min(0.95, base + rng.uniform(-0.10, 0.10)))


def synthesize_one_link(
    link_id: str,
    role_a: str,
    role_b: str,
    seed: int,
    start: date,
    end: date,
    samples_per_hour: int = 12,
    base_latency_ms: float = 1.0,
) -> Iterator[Sample]:
    """Yield utilization + jitter + latency samples for a single link across the window.

    samples_per_hour=12 → 5-minute granularity (the v2 target).
    """
    rng = PRNG(seed).stream(f"counters.link.{link_id}")
    base_util = _base_utilization(rng, role_a if role_a > role_b else role_b)
    flaky = rng.random() < 0.05  # 5% flaky links

    cur = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.min.time())
    step = timedelta(hours=1 / samples_per_hour)
    while cur < end_dt:
        load = base_util * _weekday_factor(cur) * _hour_factor(cur) * _holiday_factor(cur)
        noise = math.sin(cur.timestamp() / 600.0) * 0.04
        jitter_noise = rng.uniform(-0.06, 0.06)
        if flaky and rng.random() < 0.001:
            jitter_noise += rng.uniform(0.2, 0.4)
        util = max(0.01, min(0.99, load + noise + jitter_noise))
        yield Sample(when=cur, device_or_link_id=link_id,
                     counter="utilization_pct", value=util * 100.0)
        # Jitter sample — Gaussian-ish, scaled by utilization.
        jit_ms = max(0.0, rng.gauss(0.5 + util * 1.5, 0.3))
        if flaky and rng.random() < 0.005:
            jit_ms += rng.uniform(2.0, 8.0)  # microbursts
        yield Sample(when=cur, device_or_link_id=link_id,
                     counter="jitter_ms", value=jit_ms)
        # Latency sample — base + congestion-related growth.
        lat_ms = base_latency_ms + (util * 2.0) + rng.gauss(0, 0.15)
        yield Sample(when=cur, device_or_link_id=link_id,
                     counter="latency_ms", value=max(0.1, lat_ms))
        cur += step


def synthesize_for_industry(
    industry: str,
    samples: Iterable[Sample],
    rng: random.Random,
) -> Iterator[Sample]:
    """Apply industry-specific multipliers to base samples."""
    multipliers = INDUSTRY_SPIKE.get(industry, {})
    for s in samples:
        mult = 1.0
        for key, factor in multipliers.items():
            if _matches_spike_window(s.when, key) and rng.random() < 0.1:
                mult *= factor
        new_val = min(99.0, s.value * mult)
        yield Sample(when=s.when, device_or_link_id=s.device_or_link_id,
                     counter=s.counter, value=new_val)


def _matches_spike_window(when: datetime, key: str) -> bool:
    if key == "black_friday":
        return when.month == 11 and 22 <= when.day <= 30
    if key == "back_to_school":
        return when.month == 9 and when.day <= 14
    if key == "boxing_day":
        return when.month == 12 and 26 <= when.day <= 31
    if key == "month_end":
        return when.day >= 27
    if key == "quarter_end":
        return when.month in (3, 6, 9, 12) and when.day >= 27
    if key.startswith("shift_"):
        hour = int(key.split("_")[1])
        return when.hour == hour
    if key == "prime_evening":
        return 19 <= when.hour <= 22
    if key == "sports_event":
        return when.weekday() == 5 and 18 <= when.hour <= 23
    if key == "clinical_report":
        return when.day in (1, 15)
    return False


__all__ = [
    "CounterKind",
    "INDUSTRY_SPIKE",
    "Sample",
    "synthesize_for_industry",
    "synthesize_one_link",
]
