"""Scenario engine — inject/clear faults, run cascades, apply state mutations.

Per `docs_netgraph/01-simulation_logic.md` "Fault injection" and
`02-cascade_resolution.md` "Cascade scheduler" + BFD timing rules.

State model (Iter 9 multi-fault refactor, 2026-06-01):
- Active faults per device are stored on `Device._Device__active_fault`
  (name-mangled per zero-cheat) as a **list** — real networks regularly
  carry overlapping incidents on the same device (fiber cut + BGP flap +
  interface buffer drop). The ingest correlator groups by graph-proximity
  cluster so multi-fault alarms naturally yield ONE Situation with
  multiple alarm rows; no correlator change needed.
- `ScenarioEngine._active` is keyed by `(hostname, fault_id)` to allow
  multiple distinct fault IDs per device. Clear semantics accept either
  `target_hostname` alone (clear ALL on device) or
  `(target_hostname, fault_id)` (clear specific).
- Re-injecting the SAME (hostname, fault_id) pair is a no-op + warn;
  the previous record is preserved (HTTP 409 is obsolete).
- Cascade scheduling uses `asyncio.call_later` against catalogue delays,
  adjusted per BFD readiness (see `_adjusted_delay`).
- Counter overrides on inject mutate `device.counters` immediately;
  recovery restores baseline via `bootstrap_all` semantics.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from src.common.errors import NetgraphError
from src.common.logging import logger
from src.sim.device_registry import (
    Device,
    DeviceRegistry,
    _ActiveFault,
    get_registry,
)
from src.sim.scenarios.cascade_resolver import (
    MAX_TOTAL_TARGETS,
    TargetEndpoint,
)
from src.sim.scenarios.cascade_resolver import (
    resolve as resolve_selector,
)
from src.sim.scenarios.loader import fault as fault_by_id
from src.sim.scenarios.schema import CascadeStep, Fault

# BFD-aware hold-timer fallback (per `02-cascade_resolution.md`).
BFD_DETECTED_ALARMS: frozenset[str] = frozenset(
    {"bgp_lost", "ospf_dead", "isis_dead"}
)
HOLD_TIMER_DELAYS_MS: dict[str, int] = {
    "bgp_lost": 90_000,
    "ospf_dead": 40_000,
    "isis_dead": 30_000,
}

BFD_ENABLED_ROLES: frozenset[str] = frozenset({"P", "RR", "AMF", "SMF", "UPF"})


class FaultAlreadyActive(NetgraphError):
    """Inject attempted while the SAME fault_id is already active on the
    device. Iter 9 multi-fault model: distinct fault_ids on the same
    device are allowed; only an exact (hostname, fault_id) duplicate
    raises."""


class UnknownDevice(NetgraphError):
    """Inject targeted a device not in the registry."""


class TargetInterfaceMissing(NetgraphError):
    """Inject specified an interface name absent on the device."""


@dataclass(slots=True)
class CascadeFire:
    """One scheduled cascade event awaiting emission."""

    fault_id: str
    alarm_type: str
    primacy: int
    endpoint: TargetEndpoint
    scheduled_at: float
    fire_at: float
    conditional: str | None = None


@dataclass(slots=True)
class FaultInjection:
    """Record of one active or recently-active fault."""

    fault_id: str
    primary_device: str
    primary_interface: str | None
    injected_at: datetime
    cleared_at: datetime | None = None
    cleared_by: str | None = None       # "operator_clear" | "self_recover" | "napi_action_<id>"
    cascade_fires: list[CascadeFire] = field(default_factory=list)


def _bfd_enabled(device: Device) -> bool:
    """Per `02-cascade_resolution.md` per-device BFD flag."""
    if device.role in BFD_ENABLED_ROLES:
        return True
    return bool(device.role == "PE" and device.tier == "1")


def _adjusted_delay_ms(step: CascadeStep, target_device: Device | None) -> int:
    if step.alarm not in BFD_DETECTED_ALARMS:
        return step.delay_ms
    if target_device is None or _bfd_enabled(target_device):
        return step.delay_ms
    return HOLD_TIMER_DELAYS_MS.get(step.alarm, step.delay_ms)


class ScenarioEngine:
    """Async-aware injection control plane.

    Multi-fault per device (Iter 9, 2026-06-01): `_active` is keyed by
    `(hostname, fault_id)` so a device can carry several concurrent
    incidents. `_timers` is keyed the same way so a clear of one fault
    doesn't cancel another's cascade.
    """

    def __init__(self) -> None:
        self._active: dict[tuple[str, str], FaultInjection] = {}
        self._timers: dict[tuple[str, str], list[asyncio.TimerHandle]] = {}
        self._lock = asyncio.Lock()
        self._emission_callback: Any = None
        # `asyncio.create_task` only holds a weak reference; cascade
        # emissions can be GC'd mid-flight if we don't park the handle.
        self._tasks: set[asyncio.Task[Any]] = set()

    def _spawn(self, coro: Any, *, name: str | None = None) -> asyncio.Task[Any]:
        task = asyncio.create_task(coro, name=name)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    @property
    def active_fault_count(self) -> int:
        return len(self._active)

    def active_faults(self) -> list[FaultInjection]:
        return list(self._active.values())

    def get_active_faults(self, hostname: str) -> list[FaultInjection]:
        """All active faults on `hostname` (Iter 9 multi-fault)."""
        return [
            inj for (host, _fid), inj in self._active.items()
            if host == hostname
        ]

    def get_active(self, hostname: str) -> FaultInjection | None:
        """Back-compat helper: returns ONE active fault on the device
        (the lex-first by fault_id). Prefer `get_active_faults`."""
        faults = self.get_active_faults(hostname)
        if not faults:
            return None
        return sorted(faults, key=lambda f: f.fault_id)[0]

    def set_emission_callback(self, cb: Any) -> None:
        """Iter 3 wires this to the telemetry emitter's alarm path."""
        self._emission_callback = cb

    async def inject(
        self,
        *,
        fault_id: str,
        target_hostname: str,
        target_interface: str | None = None,
        registry: DeviceRegistry | None = None,
    ) -> FaultInjection:
        """Run pre-checks, mark active, schedule cascade. Returns immediately
        after primary alarm fires."""
        reg = registry or get_registry()
        spec = fault_by_id(fault_id)
        device = reg.get(target_hostname)
        if device is None:
            raise UnknownDevice(target_hostname)
        if target_interface is not None and target_interface not in device.interfaces:
            raise TargetInterfaceMissing(
                f"{target_hostname} has no interface {target_interface!r}"
            )
        async with self._lock:
            key = (target_hostname, fault_id)
            if key in self._active:
                # Same fault_id already active on this device. Reject the
                # duplicate; multi-fault still allows DIFFERENT fault_ids.
                raise FaultAlreadyActive(
                    f"{fault_id} already active on {target_hostname}"
                )
            now = datetime.now(tz=UTC)
            injection = FaultInjection(
                fault_id=fault_id,
                primary_device=target_hostname,
                primary_interface=target_interface,
                injected_at=now,
            )
            self._active[key] = injection
            # Append to the name-mangled private list on the runtime device
            # (Iter 9 multi-fault: device may already carry other faults).
            device._Device__active_fault.append(  # noqa: SLF001
                _ActiveFault(
                    fault_id=fault_id,
                    injected_at_iso=now.isoformat(),
                    target_interface=target_interface,
                )
            )
            self._apply_state_mutations(device, spec, target_interface)
            self._schedule_cascade(spec, device, target_interface, injection, reg)
            await self._emit(
                fault_id=fault_id,
                alarm_type=spec.primary_alarm.type,
                primacy=spec.primary_alarm.primacy,
                endpoint=TargetEndpoint(target_hostname, target_interface),
            )
            await _broadcast_inject(
                fault_id=fault_id,
                primary_device=target_hostname,
                primary_interface=target_interface,
            )
            logger.bind(process="sim").info(
                "fault injected",
                fault_id=fault_id,
                device=target_hostname,
                interface=target_interface,
                cascade_steps=len(spec.cascade),
            )
            return injection

    async def clear(
        self,
        *,
        target_hostname: str,
        fault_id: str | None = None,
        cleared_by: str = "operator_clear",
        registry: DeviceRegistry | None = None,
    ) -> list[FaultInjection]:
        """Clear active faults on a device (Iter 9 multi-fault).

        If `fault_id` is given, clear only that specific fault.
        Otherwise, clear ALL active faults on `target_hostname`.
        Returns the list of cleared injections (may be empty).
        """
        reg = registry or get_registry()
        cleared: list[FaultInjection] = []
        async with self._lock:
            if fault_id is not None:
                keys = [(target_hostname, fault_id)] if (target_hostname, fault_id) in self._active else []
            else:
                keys = [k for k in self._active if k[0] == target_hostname]
            if not keys:
                return cleared
            device = reg.get(target_hostname)
            for key in keys:
                injection = self._active.pop(key)
                for handle in self._timers.pop(key, []):
                    handle.cancel()
                spec = fault_by_id(injection.fault_id)
                if device is not None:
                    # Remove the matching _ActiveFault entry from the
                    # name-mangled list (preserving other concurrent faults).
                    device._Device__active_fault = [  # noqa: SLF001
                        af for af in device._Device__active_fault  # noqa: SLF001
                        if af.fault_id != injection.fault_id
                    ]
                    self._revert_state_mutations(
                        device, spec, injection.primary_interface,
                    )
                injection.cleared_at = datetime.now(tz=UTC)
                injection.cleared_by = cleared_by
                await self._fire_recovery(spec, device, injection, reg)
                await _broadcast_clear(
                    fault_id=injection.fault_id,
                    primary_device=injection.primary_device,
                    primary_interface=injection.primary_interface,
                    cleared_by=cleared_by,
                )
                logger.bind(process="sim").info(
                    "fault cleared",
                    fault_id=injection.fault_id,
                    device=target_hostname,
                    by=cleared_by,
                )
                cleared.append(injection)
        return cleared

    async def _emit(
        self,
        *,
        fault_id: str,
        alarm_type: str,
        primacy: int,
        endpoint: TargetEndpoint,
    ) -> None:
        # Mirror every alarm (primary + cascade) to internal-truth so the
        # operator panel sees the full picture.
        await _broadcast_alarm(
            fault_id=fault_id, alarm_type=alarm_type,
            primacy=primacy, endpoint=endpoint,
        )
        if self._emission_callback is None:
            return
        try:
            res = self._emission_callback(
                fault_id=fault_id,
                alarm_type=alarm_type,
                primacy=primacy,
                endpoint=endpoint,
            )
            if asyncio.iscoroutine(res):
                await res
        except Exception:
            logger.bind(process="sim").exception(
                "alarm emission failed", alarm=alarm_type, endpoint=endpoint.device
            )

    def _apply_state_mutations(
        self, device: Device, fault: Fault, target_interface: str | None
    ) -> None:
        """Mutate device counters / interface admin-status per fault id.

        Iter 2 ships the structural mutations needed for zero-cheat tests +
        downstream correlator. Counter overrides per
        `01-counter_matrix.md` "Counter ↔ fault interaction".
        """
        if fault.fault_id == "fiber_cut" and target_interface is not None:
            iface = device.interfaces.get(target_interface)
            if iface is not None:
                iface.oper_status = "DOWN"
        elif fault.fault_id == "high_cpu":
            device.counters["cpu_pct"] = 95.0
        elif fault.fault_id == "memory_exhaustion":
            device.counters["mem_pct"] = 98.0
        elif fault.fault_id == "thermal_alarm":
            device.counters["temperature_c"] = 75.0
        elif fault.fault_id == "transceiver_degraded" and target_interface is not None:
            device.counters[f"optical_rx_dbm:{target_interface}"] = -22.0
        elif fault.fault_id == "amf_overload":
            device.counters["cpu_pct"] = 90.0
            device.counters["n1_nas_reject_count"] = 50.0
        elif fault.fault_id in ("chassis_fault", "linecard_crash"):
            device.oper_status = "DOWN" if fault.fault_id == "chassis_fault" else "DEGRADED"
            for iface in device.interfaces.values():
                iface.oper_status = "DOWN"

    def _revert_state_mutations(
        self,
        device: Device,
        fault: Fault,
        primary_interface: str | None,
    ) -> None:
        """Undo ONLY this fault's mutations.

        Iter 9 multi-fault invariant: a device may be carrying several
        concurrent faults. Clearing one must not blanket-reset everything
        — otherwise (fiber_cut + chassis_fault) clears would silently
        flap every interface back UP and zero out CPU/mem counters that
        another active fault is still asserting. We:

        - look at the OTHER active faults still on the device (the
          cleared entry has already been popped from
          `_Device__active_fault` by the caller);
        - revert this fault's specific mutation only;
        - skip the revert when a still-active fault asserts the same
          mutation (e.g. chassis_fault holds all interfaces DOWN).
        """
        others = list(device._Device__active_fault)  # noqa: SLF001 — engine peer
        other_ids = {af.fault_id for af in others}
        device_wide_down = bool({"chassis_fault", "linecard_crash"} & other_ids)

        if fault.fault_id == "fiber_cut" and primary_interface is not None:
            if not device_wide_down:
                iface = device.interfaces.get(primary_interface)
                if iface is not None:
                    iface.oper_status = "UP"
        elif fault.fault_id == "high_cpu":
            if "amf_overload" not in other_ids:
                device.counters["cpu_pct"] = 5.0
        elif fault.fault_id == "memory_exhaustion":
            device.counters["mem_pct"] = 30.0
        elif fault.fault_id == "thermal_alarm":
            device.counters["temperature_c"] = 35.0
        elif fault.fault_id == "transceiver_degraded" and primary_interface is not None:
            device.counters.pop(f"optical_rx_dbm:{primary_interface}", None)
        elif fault.fault_id == "amf_overload":
            if "high_cpu" not in other_ids:
                device.counters["cpu_pct"] = 5.0
            device.counters.pop("n1_nas_reject_count", None)
        elif fault.fault_id in ("chassis_fault", "linecard_crash"):
            # Only flip the device + every interface back UP if no other
            # still-active fault holds the device or its interfaces DOWN.
            if not (other_ids & {"chassis_fault", "linecard_crash"}):
                device.oper_status = "UP"
                fiber_cut_ifaces: set[str] = {
                    af.target_interface  # noqa: SLF001 — _ActiveFault field
                    for af in others
                    if af.fault_id == "fiber_cut" and af.target_interface is not None
                }
                for name, iface in device.interfaces.items():
                    if name not in fiber_cut_ifaces:
                        iface.oper_status = "UP"

    def _schedule_cascade(
        self,
        fault: Fault,
        primary_device: Device,
        primary_interface: str | None,
        injection: FaultInjection,
        registry: DeviceRegistry,
    ) -> None:
        loop = asyncio.get_running_loop()
        t0 = loop.time()
        timers: list[asyncio.TimerHandle] = []
        total = 0
        for step in fault.cascade:
            targets = resolve_selector(
                step.target,
                primary_device=primary_device.hostname,
                primary_interface=primary_interface,
                registry=registry,
            )
            for endpoint in targets:
                if total >= MAX_TOTAL_TARGETS:
                    break
                total += 1
                target_dev = registry.get(endpoint.device)
                delay_ms = _adjusted_delay_ms(step, target_dev)
                fire_at = t0 + delay_ms / 1000.0
                injection.cascade_fires.append(
                    CascadeFire(
                        fault_id=fault.fault_id,
                        alarm_type=step.alarm,
                        primacy=step.primacy,
                        endpoint=endpoint,
                        scheduled_at=time.time(),
                        fire_at=fire_at,
                        conditional=step.conditional,
                    )
                )
                def _fire(
                    step: CascadeStep = step,
                    endpoint: TargetEndpoint = endpoint,
                    fault_id: str = fault.fault_id,
                ) -> None:
                    self._spawn(
                        self._emit(
                            fault_id=fault_id,
                            alarm_type=step.alarm,
                            primacy=step.primacy,
                            endpoint=endpoint,
                        ),
                        name=f"cascade:{fault_id}:{step.alarm}",
                    )

                handle = loop.call_later(delay_ms / 1000.0, _fire)
                timers.append(handle)
        if timers:
            # Key by (hostname, fault_id) so a clear of one fault doesn't
            # cancel cascade timers belonging to a different fault on the
            # same device (Iter 9 multi-fault).
            self._timers[(primary_device.hostname, fault.fault_id)] = timers

    async def _fire_recovery(
        self,
        fault: Fault,
        device: Device | None,
        injection: FaultInjection,
        registry: DeviceRegistry,
    ) -> None:
        for step in fault.recovery_cascade:
            await asyncio.sleep(step.delay_ms / 1000.0)
            targets = resolve_selector(
                step.target,
                primary_device=injection.primary_device,
                primary_interface=injection.primary_interface,
                registry=registry,
            )
            for endpoint in targets or [TargetEndpoint(
                injection.primary_device, injection.primary_interface
            )]:
                await self._emit(
                    fault_id=fault.fault_id,
                    alarm_type=step.alarm,
                    primacy=step.primacy,
                    endpoint=endpoint,
                )


async def _broadcast_inject(
    *,
    fault_id: str,
    primary_device: str,
    primary_interface: str | None,
) -> None:
    """Late-import shim to keep `engine.py` free of FastAPI/WS deps at load."""
    from src.sim.internal_truth import get_broadcaster

    await get_broadcaster().emit_injected(
        fault_id=fault_id,
        primary_device=primary_device,
        primary_interface=primary_interface,
    )


async def _broadcast_clear(
    *,
    fault_id: str,
    primary_device: str,
    primary_interface: str | None,
    cleared_by: str,
) -> None:
    from src.sim.internal_truth import get_broadcaster

    await get_broadcaster().emit_cleared(
        fault_id=fault_id,
        primary_device=primary_device,
        primary_interface=primary_interface,
        cleared_by=cleared_by,
    )


async def _broadcast_alarm(
    *,
    fault_id: str,
    alarm_type: str,
    primacy: int,
    endpoint: TargetEndpoint,
) -> None:
    from src.sim.internal_truth import get_broadcaster

    await get_broadcaster().emit_alarm(
        fault_id=fault_id,
        alarm_type=alarm_type,
        primacy=primacy,
        endpoint=endpoint,
    )


_engine: ScenarioEngine | None = None


def get_engine() -> ScenarioEngine:
    global _engine
    if _engine is None:
        _engine = ScenarioEngine()
    return _engine


def reset_engine() -> None:
    global _engine
    _engine = None


__all__ = [
    "BFD_DETECTED_ALARMS",
    "BFD_ENABLED_ROLES",
    "CascadeFire",
    "FaultAlreadyActive",
    "FaultInjection",
    "HOLD_TIMER_DELAYS_MS",
    "ScenarioEngine",
    "TargetInterfaceMissing",
    "UnknownDevice",
    "get_engine",
    "reset_engine",
]
