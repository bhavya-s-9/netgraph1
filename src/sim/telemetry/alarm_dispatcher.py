"""Alarm dispatcher — fan-out fault simulations into Splunk-shaped events.

Phase 0: callable that turns a synthetic fault description into one or more
Splunk events pushed to the global ring. Phase 1: the Splunk Adapter pulls
from here directly.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from src.sim.splunk_emitter import EventRing, render, ring, template_by_id


@dataclass(frozen=True, slots=True)
class FaultDescription:
    fault_type: str            # template_id (e.g. BGP_NEIGHBOR_DOWN)
    affected_device: str
    parameters: dict[str, Any]


def dispatch(fault: FaultDescription, when: datetime | None = None,
             target_ring: EventRing | None = None) -> int:
    """Render the fault as an event + push into the global ring. Returns 1 on success."""
    try:
        template = template_by_id(fault.fault_type)
    except KeyError:
        return 0
    event = render(template, fault.affected_device, fault.parameters, when=when)
    (target_ring or ring()).push(event)
    return 1


def dispatch_cascade(
    faults: list[FaultDescription], when: datetime | None = None,
    target_ring: EventRing | None = None,
) -> int:
    """Fire multiple faults as a cascade. Returns count successfully dispatched."""
    count = 0
    for f in faults:
        count += dispatch(f, when=when, target_ring=target_ring)
    return count


__all__ = ["FaultDescription", "dispatch", "dispatch_cascade"]
