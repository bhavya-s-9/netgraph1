"""Splunk event emitter — picks templates + parameters + emits HEC JSON.

In v2 events accumulate in an in-memory ring buffer (the splunk_adapter Phase 1
will pull from it). v3 swap is to POST to a real Splunk HEC endpoint.
"""

from __future__ import annotations

import collections
import random
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from src.sim.topology.prng import PRNG

_YAML = Path(__file__).resolve().parents[2] / "data" / "splunk_event_templates_v2.yaml"
RING_CAPACITY = 4096


@dataclass(frozen=True, slots=True)
class EventTemplate:
    id: str
    sourcetype: str
    facility: str
    severity: str
    code: str
    message_template: str
    extra_fields: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SplunkEvent:
    """Splunk HEC-shaped event ready to POST."""

    time: float
    host: str
    source: str
    sourcetype: str
    index: str
    event: dict[str, Any]

    def to_hec(self) -> dict[str, Any]:
        return {
            "time": self.time,
            "host": self.host,
            "source": self.source,
            "sourcetype": self.sourcetype,
            "index": self.index,
            "event": dict(self.event),
        }


@lru_cache(maxsize=1)
def all_templates() -> tuple[EventTemplate, ...]:
    raw = yaml.safe_load(_YAML.read_text(encoding="utf-8"))
    return tuple(
        EventTemplate(
            id=r["id"],
            sourcetype=r["sourcetype"],
            facility=r["facility"],
            severity=r["severity"],
            code=r["code"],
            message_template=r["message_template"],
            extra_fields=tuple(r.get("extra_fields") or ()),
        )
        for r in raw["templates"]
    )


def template_by_id(template_id: str) -> EventTemplate:
    for t in all_templates():
        if t.id == template_id:
            return t
    raise KeyError(f"unknown event template: {template_id!r}")


def render(template: EventTemplate, hostname: str,
           params: dict[str, Any], when: datetime | None = None) -> SplunkEvent:
    moment = (when or datetime.utcnow()).timestamp()
    msg = template.message_template.format(**params)
    return SplunkEvent(
        time=moment,
        host=hostname,
        source=hostname,
        sourcetype=template.sourcetype,
        index="network",
        event={
            "severity": template.severity,
            "facility": template.facility,
            "code": template.code,
            "message": msg,
            **{k: v for k, v in params.items()},
        },
    )


class EventRing:
    """Bounded FIFO of recent events. Used by Splunk Adapter (Phase 1)."""

    def __init__(self, capacity: int = RING_CAPACITY) -> None:
        self._buf: collections.deque[SplunkEvent] = collections.deque(maxlen=capacity)

    def push(self, ev: SplunkEvent) -> None:
        self._buf.append(ev)

    def drain(self) -> list[SplunkEvent]:
        out = list(self._buf)
        self._buf.clear()
        return out

    def peek(self, n: int = 10) -> list[SplunkEvent]:
        return list(self._buf)[-n:]

    def __len__(self) -> int:
        return len(self._buf)


_GLOBAL_RING = EventRing()


def ring() -> EventRing:
    return _GLOBAL_RING


def emit_baseline_drift(
    hostname: str,
    role: str,
    seed: int,
    when: datetime | None = None,
) -> SplunkEvent | None:
    """Background drift emission — picks a low-severity event sometimes."""
    rng = PRNG(seed).stream(f"drift.{hostname}.{(when or datetime.utcnow()).timestamp():.0f}")
    if rng.random() > 0.02:
        return None  # most ticks are quiet
    candidates = [
        "INTERFACE_FLAPPING", "BGP_NEIGHBOR_UP", "BGP_NEIGHBOR_DOWN",
        "OPTICAL_HIGH_TEMPERATURE", "CPU_THRESHOLD_EXCEEDED",
    ]
    template = template_by_id(rng.choice(candidates))
    params = {
        "interface": f"GigabitEthernet0/0/{rng.randint(1, 24)}",
        "flap_count": rng.randint(3, 8),
        "window_seconds": 60,
        "neighbor_ip": f"10.{rng.randint(1, 254)}.{rng.randint(1, 254)}.1",
        "vrf": "default",
        "previous_state": "Established",
        "new_state": "Idle",
        "duration_established_seconds": rng.randint(60, 86400),
        "neighbor_id": f"R{rng.randint(1, 9999)}",
        "temp_c": rng.randint(75, 85),
        "cpu_pct": rng.randint(75, 88),
        "threshold_pct": 80,
    }
    ev = render(template, hostname, params, when)
    _GLOBAL_RING.push(ev)
    return ev


__all__ = [
    "EventRing",
    "EventTemplate",
    "RING_CAPACITY",
    "SplunkEvent",
    "all_templates",
    "emit_baseline_drift",
    "render",
    "ring",
    "template_by_id",
]
