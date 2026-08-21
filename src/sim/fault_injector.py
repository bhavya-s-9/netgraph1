"""Random fiber-cut injector — makes the network genuinely break.

Every few minutes, picks a random data-plane link (weighted toward the
backbone), marks it as cut in a live shared store, and emits a correlated
burst of Splunk events an operator would see for a fiber cut:

  * `INTERFACE_DOWN` on both endpoint devices (2 events)
  * `LINEPROTO_DOWN` on both endpoints              (2 events)
  * `BFD_SESSION_DOWN` on both endpoints            (2 events)
  * `ISIS_ADJACENCY_DOWN` on both endpoints         (2 events)
  * `BGP_NEIGHBOR_DOWN` on both endpoints           (2 events)
  * `OPTICAL_LOW_RX_POWER` on one endpoint          (1 event  — physical hint)
  * `MPLS_FRR_ACTIVATED` on the head-end            (1 event  — protection kicked in)

Total: ~12 events, all within a few seconds, all referencing the same
interface pair. This looks EXACTLY like a fiber cut to an operator.

After a random duration (3–10 min) the cut heals: link comes back into
the graph, `INTERFACE_UP` / `LINEPROTO_UP` / `ISIS_ADJACENCY_UP` /
`BGP_NEIGHBOR_UP` events fire.

The solver reads the cut set via `active_cuts()`; the graph loader
already excludes cut links from the returned MultiGraph, so
`solver.paths` / `solver.feasibility` / `solver.isis_simulate` all see
the network in its actually-broken state. Agents never get a magic "L-042
is cut" flag — they infer it from the alarm cluster like a real engineer.
"""

from __future__ import annotations

import asyncio
import random
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from src.sim.splunk_emitter import (
    _GLOBAL_RING,
    render,
    template_by_id,
)
from src.sim.topology.models import Topology


# ─────────────────────────── config knobs ───────────────────────────

# Time between the END of one cut and the START of the next. Random
# uniform within [MIN, MAX]. Defaults tuned for demo-frequent but not
# spammy: on average ~10 min between cuts.
MIN_INTERVAL_SECONDS = 5 * 60
MAX_INTERVAL_SECONDS = 15 * 60

# How long a cut lasts before healing.
MIN_DURATION_SECONDS = 3 * 60
MAX_DURATION_SECONDS = 10 * 60

# 70 % of cuts hit a backbone link, 30 % anything else. Backbone links
# have `link_type` in {backbone_ip, subsea_backbone, backbone_terrestrial}.
BACKBONE_WEIGHT = 0.70

_BACKBONE_LINK_TYPES = frozenset({
    "backbone_ip",
    "subsea_backbone",
    "backbone_terrestrial",
    "backbone",
})


# ─────────────────────────── shared state ───────────────────────────


@dataclass
class ActiveCut:
    link_id: str
    a: str                          # device A hostname
    b: str                          # device B hostname
    a_interface: str
    b_interface: str
    started_at: datetime
    heals_at: datetime
    reason: str = "fiber_cut"

    def to_dict(self) -> dict[str, Any]:
        return {
            "link_id": self.link_id,
            "a": self.a,
            "b": self.b,
            "a_interface": self.a_interface,
            "b_interface": self.b_interface,
            "started_at": self.started_at.isoformat(),
            "heals_at": self.heals_at.isoformat(),
            "reason": self.reason,
            "duration_seconds_total": int((self.heals_at - self.started_at).total_seconds()),
        }


@dataclass
class _CutStore:
    """Thread-safe set of active cuts. Read by the solver's graph loader
    (must be safe under a solver call from any thread); written only by
    the injector's asyncio task."""

    _cuts: dict[str, ActiveCut] = field(default_factory=dict)
    _lock: threading.RLock = field(default_factory=threading.RLock)
    _total_cuts_fired: int = 0
    _total_cuts_healed: int = 0

    def add(self, cut: ActiveCut) -> None:
        with self._lock:
            self._cuts[cut.link_id] = cut
            self._total_cuts_fired += 1

    def remove(self, link_id: str) -> ActiveCut | None:
        with self._lock:
            cut = self._cuts.pop(link_id, None)
            if cut is not None:
                self._total_cuts_healed += 1
            return cut

    def is_cut(self, link_id: str) -> bool:
        with self._lock:
            return link_id in self._cuts

    def cut_link_ids(self) -> frozenset[str]:
        with self._lock:
            return frozenset(self._cuts)

    def snapshot(self) -> list[ActiveCut]:
        with self._lock:
            return list(self._cuts.values())

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "active_cuts": len(self._cuts),
                "total_fired": self._total_cuts_fired,
                "total_healed": self._total_cuts_healed,
            }

    def reset(self) -> None:
        with self._lock:
            self._cuts.clear()
            self._total_cuts_fired = 0
            self._total_cuts_healed = 0


_STORE = _CutStore()


def store() -> _CutStore:
    """Module-level accessor — the solver + HTTP debug endpoint read here."""
    return _STORE


def is_link_cut(link_id: str) -> bool:
    """Fast hot-path check used by the solver's graph loader."""
    return _STORE.is_cut(link_id)


def active_cuts() -> list[ActiveCut]:
    return _STORE.snapshot()


# ─────────────────────────── link picking ───────────────────────────


def _pick_random_link(topology: Topology, rng: random.Random) -> Any:
    """Weighted pick — backbone links preferred. Returns the TopoLink or None."""
    data_plane = [
        l for l in topology.links if getattr(l, "link_role", None) == "data_plane"
    ]
    if not data_plane:
        return None
    backbone = [l for l in data_plane if l.link_type in _BACKBONE_LINK_TYPES]
    non_backbone = [l for l in data_plane if l.link_type not in _BACKBONE_LINK_TYPES]

    # Coin-flip which pool to draw from; fall back to the other if empty.
    if rng.random() < BACKBONE_WEIGHT and backbone:
        pool = backbone
    elif non_backbone:
        pool = non_backbone
    else:
        pool = backbone
    if not pool:
        return None
    return rng.choice(pool)


# ─────────────────────────── event bursts ───────────────────────────


def _push(template_id: str, host: str, params: dict[str, Any], when: datetime) -> None:
    """Render a template + push onto the shared Splunk ring. Silently swallow
    KeyError so a template rename doesn't crash the injector."""
    try:
        template = template_by_id(template_id)
    except KeyError:
        return
    try:
        ev = render(template, host, params, when)
    except KeyError:
        # message_template needs a field we didn't supply — drop this one
        # event rather than crashing the whole cut.
        return
    _GLOBAL_RING.push(ev)


def _emit_cut_burst(cut: ActiveCut, when: datetime | None = None) -> int:
    """Emit the ~12-event alarm cluster for a fresh cut. Returns event count."""
    moment = when or datetime.utcnow()
    n = 0
    common_a = {
        "interface": cut.a_interface,
        "neighbor_ip": f"10.{hash(cut.b) % 254 + 1}.{hash(cut.link_id) % 254 + 1}.1",
        "neighbor_id": cut.b,
        "vrf": "default",
        "previous_state": "Established",
        "new_state": "Idle",
        "duration_established_seconds": 86400,
        "lsp_name": f"lsp-{cut.a}-{cut.b}",
        "backup_id": f"backup-{cut.link_id}",
        "rx_power_dbm": -30.0,
        "threshold_dbm": -20.0,
    }
    common_b = dict(common_a, interface=cut.b_interface, neighbor_id=cut.a)

    # Endpoint A alarm cluster
    for tid, params in (
        ("INTERFACE_DOWN", common_a),
        ("LINEPROTO_DOWN", common_a),
        ("BFD_SESSION_DOWN", common_a),
        ("ISIS_ADJACENCY_DOWN", common_a),
        ("BGP_NEIGHBOR_DOWN", common_a),
        ("OPTICAL_LOW_RX_POWER", common_a),
    ):
        _push(tid, cut.a, params, moment)
        n += 1

    # Endpoint B alarm cluster (mirror — a fiber cut is bilateral)
    for tid, params in (
        ("INTERFACE_DOWN", common_b),
        ("LINEPROTO_DOWN", common_b),
        ("BFD_SESSION_DOWN", common_b),
        ("ISIS_ADJACENCY_DOWN", common_b),
        ("BGP_NEIGHBOR_DOWN", common_b),
    ):
        _push(tid, cut.b, params, moment)
        n += 1

    # Head-end MPLS FRR kicks in (protection triggered)
    _push("MPLS_FRR_ACTIVATED", cut.a, common_a, moment)
    n += 1

    return n


def _emit_heal_burst(cut: ActiveCut, when: datetime | None = None) -> int:
    """Emit the up/recovery cluster when a cut heals."""
    moment = when or datetime.utcnow()
    n = 0
    common_a = {
        "interface": cut.a_interface,
        "neighbor_ip": f"10.{hash(cut.b) % 254 + 1}.{hash(cut.link_id) % 254 + 1}.1",
        "neighbor_id": cut.b,
        "vrf": "default",
        "previous_state": "Idle",
        "new_state": "Established",
        "duration_established_seconds": 0,
        "lsp_name": f"lsp-{cut.a}-{cut.b}",
        "backup_id": f"backup-{cut.link_id}",
    }
    common_b = dict(common_a, interface=cut.b_interface, neighbor_id=cut.a)

    for tid, params in (
        ("INTERFACE_UP", common_a),
        ("ISIS_ADJACENCY_UP", common_a),
        ("BGP_NEIGHBOR_UP", common_a),
    ):
        _push(tid, cut.a, params, moment)
        n += 1
    for tid, params in (
        ("INTERFACE_UP", common_b),
        ("ISIS_ADJACENCY_UP", common_b),
        ("BGP_NEIGHBOR_UP", common_b),
    ):
        _push(tid, cut.b, params, moment)
        n += 1
    return n


# ─────────────────────────── injector loop ───────────────────────────


@dataclass
class FaultInjector:
    topology: Topology
    seed: int = 42
    min_interval_s: float = MIN_INTERVAL_SECONDS
    max_interval_s: float = MAX_INTERVAL_SECONDS
    min_duration_s: float = MIN_DURATION_SECONDS
    max_duration_s: float = MAX_DURATION_SECONDS
    _task: asyncio.Task[None] | None = field(init=False, default=None)
    _rng: random.Random = field(init=False)

    def __post_init__(self) -> None:
        self._rng = random.Random(self.seed)

    async def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None

    async def _loop(self) -> None:
        """Main scheduling loop — wait, cut, wait for heal, repeat."""
        while True:
            wait = self._rng.uniform(self.min_interval_s, self.max_interval_s)
            try:
                await asyncio.sleep(wait)
            except asyncio.CancelledError:
                raise
            try:
                await self._fire_one_cut()
            except asyncio.CancelledError:
                raise
            except Exception:
                import traceback
                traceback.print_exc()

    async def _fire_one_cut(self) -> None:
        link = _pick_random_link(self.topology, self._rng)
        if link is None:
            return
        link_id = link.link_id or f"{link.a}--{link.b}"
        # Skip if this link is somehow already cut (rare — pool is large).
        if _STORE.is_cut(link_id):
            return

        duration = self._rng.uniform(self.min_duration_s, self.max_duration_s)
        now = datetime.utcnow()
        cut = ActiveCut(
            link_id=link_id,
            a=link.a, b=link.b,
            a_interface=link.a_interface or "GigabitEthernet0/0/1",
            b_interface=link.b_interface or "GigabitEthernet0/0/1",
            started_at=now,
            heals_at=now + timedelta(seconds=duration),
        )
        _STORE.add(cut)
        n_events = _emit_cut_burst(cut, now)
        # Reload the topology cache so the solver picks up the new cut set
        # on its next call. (The cache is mtime-aware but our store is a
        # separate signal — force a rebuild.)
        _reset_topology_cache()
        print(
            f"[injector] FIRE cut on {link_id} ({link.a}↔{link.b}) — "
            f"{n_events} events emitted — heals in {int(duration)}s"
        )

        # Wait out the cut, then heal.
        try:
            await asyncio.sleep(duration)
        except asyncio.CancelledError:
            # On cancel, still try to heal so the graph isn't left broken.
            self._heal_now(cut)
            raise
        self._heal_now(cut)

    def _heal_now(self, cut: ActiveCut) -> None:
        if _STORE.remove(cut.link_id) is None:
            return
        n = _emit_heal_burst(cut)
        _reset_topology_cache()
        print(f"[injector] HEAL cut on {cut.link_id} — {n} up-events emitted")


def _reset_topology_cache() -> None:
    """Force the solver's topology view to rebuild next time it's asked.
    Broken out so imports stay lazy (solver imports us via `is_link_cut`)."""
    try:
        from src.solver.graph import reset_topology_cache
        reset_topology_cache()
    except Exception:
        pass


__all__ = [
    "ActiveCut",
    "FaultInjector",
    "active_cuts",
    "is_link_cut",
    "store",
]
