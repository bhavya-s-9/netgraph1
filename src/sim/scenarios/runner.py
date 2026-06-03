"""Scenario runner — resolves selectors + schedules per-step injects.

Per `docs_netgraph/02-scenarios_catalogue.md` § Runner semantics +
`scenario_schema.py` selector vocabulary.

Iter 9.2 (2026-06-01) lands the deterministic selector resolver +
per-step scheduler. A scenario's `default_target` resolves first (binds
`$self` to a concrete hostname); each step's selector then runs against
the live device registry + the previous steps' resolved targets.

Selectors:
  - by_self                — `$self` (the scenario's default_target)
  - by_hostname            — exact hostname
  - by_role_in_site        — random device with `role` in `$self`'s site
  - by_random_in_site      — random device in `$self`'s site
  - by_role_in_region      — random device with `role` in `$self`'s region (or `region` field)
  - by_random_in_region    — random device in the region
  - by_role_global         — random device with `role` anywhere
  - by_random_global       — random device anywhere
  - by_neighbour           — N-hop neighbour of a prior step's resolved target
  - by_link_endpoint       — the "other" or "near" endpoint of a link from a prior step

Steps fire at `offset_seconds` after `POST /sim/scenarios/<id>/run`.
Per-step `duration_seconds` (if set) triggers auto-clear via the
ScenarioEngine.
"""

from __future__ import annotations

import asyncio
import random
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from src.common.logging import logger
from src.sim.device_registry import Device, DeviceRegistry, get_registry
from src.sim.scenarios.engine import (
    FaultAlreadyActive,
    ScenarioEngine,
    TargetInterfaceMissing,
    UnknownDevice,
    get_engine,
)
from src.sim.scenarios.scenario_schema import (
    Scenario,
    Selector,
    Step,
)

# Per-step auto-clear tasks; held strongly so the asyncio GC doesn't
# cancel them while the scenario is still running.
_STEP_TASKS: set[asyncio.Task[Any]] = set()


@dataclass(slots=True)
class StepExecution:
    """One step's resolution + outcome."""

    step_index: int
    fault_id: str
    resolved_device: str | None = None
    resolved_interface: str | None = None
    fired_at: str | None = None
    error: str | None = None
    duration_seconds: int | None = None


@dataclass(slots=True)
class ScenarioRun:
    """Live state of a `POST /sim/scenarios/<id>/run` invocation."""

    run_id: str
    scenario_id: str
    started_at: datetime
    completed_at: datetime | None = None
    cancelled: bool = False
    steps: list[StepExecution] = field(default_factory=list)
    task: asyncio.Task[None] | None = field(default=None, repr=False)


class ScenarioRunError(RuntimeError):
    """Selector resolution or scheduling failed."""


def _seed_rng(scenario_id: str, run_id: str) -> random.Random:
    """Deterministic per-run RNG so re-running the same scenario yields the
    same selector resolutions when the topology hasn't changed."""
    return random.Random(f"{scenario_id}|{run_id}")


def _resolve_default_target(
    scenario: Scenario, rng: random.Random, registry: DeviceRegistry,
) -> Device:
    """Pick `$self` per `scenario.default_target.selector`."""
    sel = scenario.default_target.selector
    devices = list(registry.all())
    if sel.kind == "by_hostname":
        dev = registry.get(sel.hostname or "")
        if dev is None:
            raise ScenarioRunError(
                f"default_target by_hostname={sel.hostname!r}: device not found"
            )
        return dev
    if sel.kind == "by_random_global":
        if sel.role:
            devices = [d for d in devices if d.role == sel.role]
        if not devices:
            raise ScenarioRunError("default_target by_random_global: no candidates")
        return rng.choice(sorted(devices, key=lambda d: d.hostname))
    if sel.kind == "by_role_global":
        cands = sorted(
            (d for d in devices if d.role == sel.role),
            key=lambda d: d.hostname,
        )
        if not cands:
            raise ScenarioRunError(
                f"default_target by_role_global role={sel.role!r}: no candidates"
            )
        return rng.choice(cands)
    raise ScenarioRunError(
        f"default_target selector kind {sel.kind!r} not supported for $self"
    )


def _resolve_selector(
    sel: Selector,
    *,
    self_device: Device,
    prior_steps: list[StepExecution],
    rng: random.Random,
    registry: DeviceRegistry,
) -> Device:
    """Resolve a step's selector against the live registry + prior steps."""
    devices = list(registry.all())

    if sel.kind == "by_self":
        return self_device

    if sel.kind == "by_hostname":
        d = registry.get(sel.hostname or "")
        if d is None:
            raise ScenarioRunError(f"by_hostname={sel.hostname!r}: not found")
        return d

    if sel.kind in ("by_role_in_site", "by_random_in_site"):
        cands = [d for d in devices if d.site_id == self_device.site_id]
        if sel.kind == "by_role_in_site":
            cands = [d for d in cands if d.role == sel.role]
        cands.sort(key=lambda d: d.hostname)
        if not cands:
            raise ScenarioRunError(
                f"{sel.kind} (site={self_device.site_id}, role={sel.role}): no candidates"
            )
        return rng.choice(cands)

    if sel.kind in ("by_role_in_region", "by_random_in_region"):
        region = sel.region or self_device.region
        cands = [d for d in devices if d.region == region]
        if sel.kind == "by_role_in_region":
            cands = [d for d in cands if d.role == sel.role]
        cands.sort(key=lambda d: d.hostname)
        if not cands:
            raise ScenarioRunError(
                f"{sel.kind} (region={region}, role={sel.role}): no candidates"
            )
        return rng.choice(cands)

    if sel.kind in ("by_role_global", "by_random_global"):
        cands = devices
        if sel.kind == "by_role_global":
            cands = [d for d in cands if d.role == sel.role]
        cands.sort(key=lambda d: d.hostname)
        if not cands:
            raise ScenarioRunError(f"{sel.kind} (role={sel.role}): no candidates")
        return rng.choice(cands)

    if sel.kind == "by_neighbour":
        if sel.of_step is None or sel.hops is None:
            raise ScenarioRunError("by_neighbour requires of_step + hops")
        try:
            prior = prior_steps[sel.of_step]
        except IndexError as exc:
            raise ScenarioRunError(
                f"by_neighbour of_step={sel.of_step}: out of range"
            ) from exc
        if prior.resolved_device is None:
            raise ScenarioRunError(
                f"by_neighbour of_step={sel.of_step}: prior step did not resolve"
            )
        # Use neighbour discovery via the registry's links.
        nb_hosts = sorted(_n_hop_neighbours(
            prior.resolved_device, sel.hops, registry,
        ))
        if not nb_hosts:
            raise ScenarioRunError(
                f"by_neighbour: no {sel.hops}-hop neighbours of {prior.resolved_device}"
            )
        chosen = rng.choice(nb_hosts)
        d = registry.get(chosen)
        if d is None:
            raise ScenarioRunError(f"by_neighbour: registry missing {chosen}")
        return d

    if sel.kind == "by_link_endpoint":
        if sel.of_step is None or sel.end is None:
            raise ScenarioRunError("by_link_endpoint requires of_step + end")
        try:
            prior = prior_steps[sel.of_step]
        except IndexError as exc:
            raise ScenarioRunError(
                f"by_link_endpoint of_step={sel.of_step}: out of range"
            ) from exc
        if prior.resolved_device is None or prior.resolved_interface is None:
            raise ScenarioRunError(
                "by_link_endpoint: prior step lacks device + interface"
            )
        if sel.end == "near":
            d = registry.get(prior.resolved_device)
            if d is None:
                raise ScenarioRunError(
                    f"by_link_endpoint near: registry missing {prior.resolved_device}"
                )
            return d
        # end == "other" — look up the peer hanging off the prior step's
        # interface. Earlier code returned `self_device` as a placeholder
        # so multi-hop scenarios silently targeted the source.
        near_dev = registry.get(prior.resolved_device)
        if near_dev is None:
            raise ScenarioRunError(
                f"by_link_endpoint other: registry missing {prior.resolved_device}"
            )
        iface = near_dev.interfaces.get(prior.resolved_interface)
        if iface is None:
            raise ScenarioRunError(
                f"by_link_endpoint other: {prior.resolved_device} has no "
                f"interface {prior.resolved_interface}"
            )
        peer_host = getattr(iface, "peer_device", None)
        if not peer_host:
            raise ScenarioRunError(
                f"by_link_endpoint other: {prior.resolved_device}/"
                f"{prior.resolved_interface} has no link peer"
            )
        peer_dev = registry.get(peer_host)
        if peer_dev is None:
            raise ScenarioRunError(
                f"by_link_endpoint other: registry missing peer {peer_host}"
            )
        return peer_dev

    raise ScenarioRunError(f"unknown selector kind: {sel.kind!r}")


def _n_hop_neighbours(
    hostname: str, hops: int, registry: DeviceRegistry,
) -> set[str]:
    """BFS over the registry's link adjacency to depth `hops`. Excludes
    `hostname` itself."""
    frontier: set[str] = {hostname}
    visited: set[str] = {hostname}
    for _ in range(hops):
        next_frontier: set[str] = set()
        for host in frontier:
            dev = registry.get(host)
            if dev is None:
                continue
            for iface in dev.interfaces.values():
                # Interface model field is `peer_device` — earlier code
                # read `peer_hostname` which never existed, so the
                # `by_neighbour` selector silently returned no targets.
                peer = getattr(iface, "peer_device", None)
                if peer and peer not in visited:
                    next_frontier.add(peer)
                    visited.add(peer)
        frontier = next_frontier
        if not frontier:
            break
    visited.discard(hostname)
    return visited


def _pick_interface(
    device: Device, rng: random.Random,
) -> str | None:
    """Pick a deterministic interface for steps that need one."""
    if not device.interfaces:
        return None
    return rng.choice(sorted(device.interfaces.keys()))


async def _run_steps(
    run: ScenarioRun,
    scenario: Scenario,
    self_device: Device,
    rng: random.Random,
    registry: DeviceRegistry,
    engine: ScenarioEngine,
) -> None:
    """Step scheduler. Sleeps each step's offset_seconds, resolves the
    selector, injects, optionally schedules auto-clear after the step's
    own duration_seconds (independent of engine-level auto-clear)."""
    log = logger.bind(process="sim", component="scenario_runner", run_id=run.run_id)
    started_mono = asyncio.get_running_loop().time()
    for i, step in enumerate(scenario.steps):
        target_at = started_mono + step.offset_seconds
        delay = max(0.0, target_at - asyncio.get_running_loop().time())
        if delay > 0:
            try:
                await asyncio.sleep(delay)
            except asyncio.CancelledError:
                run.cancelled = True
                return

        exec_row = StepExecution(
            step_index=i, fault_id=step.fault_id,
            duration_seconds=step.duration_seconds,
        )
        run.steps.append(exec_row)
        try:
            device = _resolve_selector(
                step.selector,
                self_device=self_device,
                prior_steps=run.steps[:-1],
                rng=rng,
                registry=registry,
            )
            iface = _pick_interface(device, rng)
            await engine.inject(
                fault_id=step.fault_id,
                target_hostname=device.hostname,
                target_interface=iface,
                registry=registry,
            )
            exec_row.resolved_device = device.hostname
            exec_row.resolved_interface = iface
            exec_row.fired_at = datetime.now(tz=UTC).isoformat()
            log.info(
                "step fired", step=i, fault=step.fault_id,
                device=device.hostname, interface=iface,
            )
            if step.duration_seconds is not None:
                task = asyncio.create_task(
                    _auto_clear_step(
                        device.hostname, step.fault_id, step.duration_seconds,
                        engine, registry,
                    ),
                    name=f"step-auto-clear:{device.hostname}:{step.fault_id}",
                )
                _STEP_TASKS.add(task)
                task.add_done_callback(_STEP_TASKS.discard)
        except (
            ScenarioRunError, UnknownDevice, TargetInterfaceMissing,
            FaultAlreadyActive,
        ) as exc:
            exec_row.error = f"{type(exc).__name__}: {exc}"
            log.warning("step failed", step=i, error=exec_row.error)
        except Exception as exc:  # noqa: BLE001
            exec_row.error = f"{type(exc).__name__}: {exc}"
            log.error("step raised", step=i, error=exec_row.error)

    run.completed_at = datetime.now(tz=UTC)


async def _auto_clear_step(
    hostname: str, fault_id: str, duration_seconds: int,
    engine: ScenarioEngine, registry: DeviceRegistry,
) -> None:
    try:
        await asyncio.sleep(duration_seconds)
    except asyncio.CancelledError:
        return
    await engine.clear(
        target_hostname=hostname,
        fault_id=fault_id,
        cleared_by="scenario_step_duration",
        registry=registry,
    )


class ScenarioRunner:
    """Process-singleton runner. Holds run history + active asyncio tasks."""

    def __init__(self) -> None:
        self._runs: dict[str, ScenarioRun] = {}
        self._lock = asyncio.Lock()

    def list_runs(self) -> list[ScenarioRun]:
        return sorted(self._runs.values(), key=lambda r: r.started_at, reverse=True)

    def active_runs(self) -> list[ScenarioRun]:
        return [r for r in self._runs.values() if r.completed_at is None and not r.cancelled]

    def get_run(self, run_id: str) -> ScenarioRun | None:
        return self._runs.get(run_id)

    async def start_run(
        self,
        scenario: Scenario,
        *,
        registry: DeviceRegistry | None = None,
        engine: ScenarioEngine | None = None,
    ) -> ScenarioRun:
        reg = registry or get_registry()
        eng = engine or get_engine()
        run = ScenarioRun(
            run_id=str(uuid.uuid4()),
            scenario_id=scenario.id,
            started_at=datetime.now(tz=UTC),
        )
        rng = _seed_rng(scenario.id, run.run_id)
        try:
            self_device = _resolve_default_target(scenario, rng, reg)
        except ScenarioRunError as exc:
            run.completed_at = datetime.now(tz=UTC)
            run.steps.append(StepExecution(
                step_index=-1, fault_id="(default_target)", error=str(exc),
            ))
            self._runs[run.run_id] = run
            return run
        task = asyncio.create_task(
            _run_steps(run, scenario, self_device, rng, reg, eng),
            name=f"scenario[{scenario.id}:{run.run_id[:8]}]",
        )
        run.task = task
        self._runs[run.run_id] = run
        return run

    async def cancel_run(self, run_id: str) -> str:
        """Returns 'cancelled', 'not_found', or 'run_already_terminated'."""
        run = self._runs.get(run_id)
        if run is None:
            return "not_found"
        async with self._lock:
            if run.task is None or run.task.done() or run.cancelled or run.completed_at is not None:
                return "run_already_terminated"
            run.task.cancel()
            run.cancelled = True
        return "cancelled"


_RUNNER: ScenarioRunner | None = None


def get_runner() -> ScenarioRunner:
    global _RUNNER
    if _RUNNER is None:
        _RUNNER = ScenarioRunner()
    return _RUNNER


def reset_runner() -> None:
    global _RUNNER
    _RUNNER = None


def run_to_dict(run: ScenarioRun) -> dict[str, Any]:
    return {
        "run_id": run.run_id,
        "scenario_id": run.scenario_id,
        "started_at": run.started_at.isoformat(),
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        "cancelled": run.cancelled,
        "step_count": len(run.steps),
        "steps": [
            {
                "step_index": s.step_index,
                "fault_id": s.fault_id,
                "resolved_device": s.resolved_device,
                "resolved_interface": s.resolved_interface,
                "fired_at": s.fired_at,
                "error": s.error,
                "duration_seconds": s.duration_seconds,
            }
            for s in run.steps
        ],
    }


__all__ = [
    "ScenarioRun",
    "ScenarioRunError",
    "ScenarioRunner",
    "StepExecution",
    "get_runner",
    "reset_runner",
    "run_to_dict",
]
