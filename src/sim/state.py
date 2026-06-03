"""Sim-process singleton state.

Holds the generated `Topology`, `IpBgpPlan`, and `BssBundle` plus the live
`DeviceRegistry`. Built once on sim startup; rebuilt on `POST /sim/reset`.
"""

from __future__ import annotations

from dataclasses import dataclass
from threading import RLock

from src.sim.bss.generator import BssBundle
from src.sim.topology.builder import Topology
from src.sim.topology.ip_plan import IpBgpPlan


@dataclass(slots=True)
class SimState:
    """Live state of the simulator process."""

    topology: Topology
    plan: IpBgpPlan
    bss: BssBundle
    ready: bool = False


_state: SimState | None = None
_lock = RLock()


def get_state() -> SimState | None:
    with _lock:
        return _state


def set_state(state: SimState) -> None:
    global _state
    with _lock:
        _state = state


def reset_state() -> None:
    global _state
    with _lock:
        _state = None


__all__ = ["SimState", "get_state", "reset_state", "set_state"]
