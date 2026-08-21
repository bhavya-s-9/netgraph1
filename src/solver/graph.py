"""Topology graph loader + SRLG indexing.

Loads `data/manifest/topology.json` into a `networkx.MultiGraph` (parallel
edges between the same pair allowed — common in OBS backbone) with the
attributes the rest of the solver needs.

SRLG (Shared-Risk Link Group) — Round-5 critical gap. Two links share an
SRLG if:

  * `srlg:cable:{cable_system_id}` — both ride the same subsea cable system
    (one cable cut takes both down).
  * `srlg:carrier:{carrier_id}` — both delivered by the same carrier (one
    carrier-side outage takes both down).

Each edge carries `srlgs: frozenset[str]`; two edges are SRLG-disjoint iff
their srlg sets are disjoint.

Loader is mtime-aware so re-bootstrapped manifests are picked up without a
process restart (audit pattern from Phase 1).
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any

import networkx as nx

_MANIFEST = Path(__file__).resolve().parents[2] / "data" / "manifest" / "topology.json"


class TopologyValidationError(ValueError):
    """Raised when the loaded manifest is missing a critical link/device field.

    Preferred to silently defaulting `capacity_gbps` or `latency_ms` to 0 —
    a zero-capacity link is indistinguishable from an unknown-capacity link
    once it lands in the solver, and both filter as "no path".
    """


# Fields that MUST be present on every link (missing → hard failure).
# `capacity_gbps` and `latency_ms` are load-bearing for path/feasibility
# calculations; the endpoints and link_id are indispensable for indexing.
# `jitter_ms` and `isis_metric` are audited but tolerated as `None` /
# defaulted (jitter 0 is genuinely rare; metric defaults to 1).
REQUIRED_LINK_FIELDS: tuple[str, ...] = ("a", "b", "capacity_gbps", "latency_ms")


@dataclass(frozen=True, slots=True)
class TopologyStats:
    """Validation report emitted by the loader. Surfaced via /health so an
    operator can see at a glance whether the manifest is complete."""

    devices: int
    links: int
    links_missing_capacity: int
    links_missing_latency: int
    links_missing_jitter: int
    links_missing_link_id: int
    links_missing_carrier: int
    links_missing_cable: int

    def as_dict(self) -> dict[str, int]:
        return {
            "devices": self.devices,
            "links": self.links,
            "links_missing_capacity": self.links_missing_capacity,
            "links_missing_latency": self.links_missing_latency,
            "links_missing_jitter": self.links_missing_jitter,
            "links_missing_link_id": self.links_missing_link_id,
            "links_missing_carrier": self.links_missing_carrier,
            "links_missing_cable": self.links_missing_cable,
        }


@dataclass
class TopologyView:
    """Immutable view of a loaded topology.

    Public surface: `graph` (networkx MultiGraph), `edge_index`, `srlgs`,
    helper queries. Held under a lock by the module-level loader.
    """

    graph: nx.MultiGraph
    edge_index: dict[str, tuple[str, str, int]]      # link_id -> (u, v, key)
    srlgs: dict[str, frozenset[tuple[str, str, int]]]  # srlg_id -> set of edge triples
    topology_hash: str
    captured_devices: int
    captured_links: int
    stats: TopologyStats | None = None

    @cached_property
    def device_index(self) -> dict[str, dict[str, Any]]:
        return dict(self.graph.nodes(data=True))

    def edge_srlgs(self, u: str, v: str, key: int) -> frozenset[str]:
        return self.graph.edges[u, v, key].get("srlgs", frozenset())

    def find_edge(self, link_id: str) -> tuple[str, str, int] | None:
        return self.edge_index.get(link_id)


@dataclass
class _Loader:
    path: Path = _MANIFEST
    _view: TopologyView | None = None
    _mtime: float | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def load(self) -> TopologyView:
        with self._lock:
            if not self.path.exists():
                if self._view is None:
                    self._view = _empty_view()
                return self._view
            mtime = self.path.stat().st_mtime
            if self._view is not None and self._mtime == mtime:
                return self._view
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self._view = _build_view(data)
            self._mtime = mtime
            return self._view

    def reset(self) -> None:
        with self._lock:
            self._view = None
            self._mtime = None


_LOADER = _Loader()


def topology() -> TopologyView:
    """Return the current network view — with any actively-cut links
    excluded so the solver sees the network in its real broken state.

    The base view is cached (loaded once from the manifest, invalidated on
    mtime change). Fault-injector cuts are a separate live signal — we
    apply them per-call by building a lightweight filtered view. Cheap:
    edge_subgraph is O(edges), no re-parse of the 20 MB manifest.
    """
    base = _LOADER.load()
    # Lazy import to avoid a hard sim → solver import cycle at package load.
    try:
        from src.sim.fault_injector import store as cut_store
        cut_ids = cut_store().cut_link_ids()
    except Exception:
        cut_ids = frozenset()
    if not cut_ids:
        return base
    return _view_with_cuts_excluded(base, cut_ids)


def _view_with_cuts_excluded(
    base: TopologyView, cut_link_ids: frozenset[str],
) -> TopologyView:
    """Rebuild a TopologyView with the given link_ids dropped."""
    keep_edges = [
        (u, v, k) for u, v, k, lid in base.graph.edges(keys=True, data="link_id")
        if lid not in cut_link_ids
    ]
    g_filtered = base.graph.edge_subgraph(keep_edges).copy()
    # Preserve node attrs for any device that might now be isolated.
    for n, attrs in base.graph.nodes(data=True):
        if n not in g_filtered:
            g_filtered.add_node(n, **attrs)
    edge_index = {
        lid: triple for lid, triple in base.edge_index.items()
        if lid not in cut_link_ids
    }
    srlgs = {
        srlg_id: frozenset(t for t in members
                           if base.graph.edges[t].get("link_id") not in cut_link_ids)
        for srlg_id, members in base.srlgs.items()
    }
    # Include the cut set in the hash so downstream proof / audit records
    # can see "this answer was computed against a network with N cuts."
    cut_signature = ",".join(sorted(cut_link_ids))
    hashed = f"{base.topology_hash}::cuts={cut_signature}" if cut_signature else base.topology_hash
    return TopologyView(
        graph=g_filtered,
        edge_index=edge_index,
        srlgs=srlgs,
        topology_hash=hashed,
        captured_devices=base.captured_devices,
        captured_links=base.captured_links - len(cut_link_ids),
        stats=base.stats,
    )


def reset_topology_cache() -> None:
    _LOADER.reset()


def set_manifest_path(path: Path) -> None:
    """Test/dev hook — point at a temporary manifest."""
    _LOADER.path = path
    _LOADER.reset()


def _empty_view() -> TopologyView:
    return TopologyView(
        graph=nx.MultiGraph(),
        edge_index={},
        srlgs={},
        topology_hash="empty",
        captured_devices=0,
        captured_links=0,
        stats=TopologyStats(0, 0, 0, 0, 0, 0, 0, 0),
    )


def _validate_link(link: dict[str, Any], idx: int) -> None:
    """Raise TopologyValidationError with a specific field name + link index
    so an operator can find the bad record in a 20 MB manifest.

    Only fields whose absence would cause the solver to silently produce a
    wrong answer are enforced. `jitter_ms`, `carrier_id`, `cable_system_id`
    are audited (counted in TopologyStats) but not fatal — a missing carrier
    just means no SRLG carrier constraint, which is degraded but detectable.
    """
    for field_name in REQUIRED_LINK_FIELDS:
        if field_name not in link or link[field_name] is None:
            raise TopologyValidationError(
                f"link #{idx} ({link.get('link_id') or link.get('a')} → "
                f"{link.get('b')}): missing required field {field_name!r}. "
                f"Refusing to silently default to 0 — a missing "
                f"{field_name!r} would be indistinguishable from a "
                f"legitimate zero in solver output. Fix the manifest."
            )
    if float(link["capacity_gbps"]) < 0:
        raise TopologyValidationError(
            f"link #{idx} ({link.get('link_id')}): capacity_gbps "
            f"={link['capacity_gbps']} is negative"
        )
    if float(link["latency_ms"]) < 0:
        raise TopologyValidationError(
            f"link #{idx} ({link.get('link_id')}): latency_ms "
            f"={link['latency_ms']} is negative"
        )


def _build_view(data: dict[str, Any]) -> TopologyView:
    g: nx.MultiGraph = nx.MultiGraph()
    for d in data.get("devices", []):
        g.add_node(d["hostname"], **d)

    edge_index: dict[str, tuple[str, str, int]] = {}
    srlgs: dict[str, set[tuple[str, str, int]]] = {}

    missing_capacity = 0   # counted for stats but validated to always be 0
    missing_latency  = 0   # (kept as counters in case we relax validation)
    missing_jitter   = 0
    missing_link_id  = 0
    missing_carrier  = 0
    missing_cable    = 0

    for idx, link in enumerate(data.get("links", [])):
        _validate_link(link, idx)

        a, b = link["a"], link["b"]
        edge_srlgs: set[str] = set()
        cable = link.get("cable_system_id")
        if cable:
            edge_srlgs.add(f"cable:{cable}")
        else:
            missing_cable += 1
        carrier = link.get("carrier_id")
        if carrier:
            edge_srlgs.add(f"carrier:{carrier}")
        else:
            missing_carrier += 1

        # link_id is REQUIRED but we synthesise one as last resort so the
        # loader is still resilient to older manifest schemas. Count the
        # synthesis for the audit stats.
        link_id = link.get("link_id")
        if not link_id:
            link_id = f"{a}--{b}--{link.get('a_interface', '')}"
            missing_link_id += 1

        # jitter is tolerated as None → propagate None so downstream can
        # distinguish "no jitter measurement" from "jitter=0 ms".
        jit = link.get("jitter_ms")
        if jit is None:
            missing_jitter += 1
        jit_val = float(jit) if jit is not None else None

        attrs: dict[str, Any] = {
            "link_id": link_id,
            "link_type": link.get("link_type"),
            "link_role": link.get("link_role"),
            "capacity_gbps": float(link["capacity_gbps"]),
            "latency_ms": float(link["latency_ms"]),
            "jitter_ms": jit_val,
            "isis_metric": int(link.get("isis_metric", 1)),
            "carrier_id": carrier,
            "cable_system_id": cable,
            "cost_band": link.get("cost_band", "mid"),
            "transit_quality": link.get("transit_quality", "standard"),
            "a_interface": link.get("a_interface"),
            "b_interface": link.get("b_interface"),
            "srlgs": frozenset(edge_srlgs),
        }
        key = g.add_edge(a, b, **attrs)
        edge_index[link_id] = (a, b, key)
        for srlg_id in edge_srlgs:
            srlgs.setdefault(srlg_id, set()).add((a, b, key))

    stats = TopologyStats(
        devices=len(data.get("devices", [])),
        links=len(data.get("links", [])),
        links_missing_capacity=missing_capacity,
        links_missing_latency=missing_latency,
        links_missing_jitter=missing_jitter,
        links_missing_link_id=missing_link_id,
        links_missing_carrier=missing_carrier,
        links_missing_cable=missing_cable,
    )

    return TopologyView(
        graph=g,
        edge_index=edge_index,
        srlgs={k: frozenset(v) for k, v in srlgs.items()},
        topology_hash=str(data.get("topology_hash", "unknown")),
        captured_devices=stats.devices,
        captured_links=stats.links,
        stats=stats,
    )


def data_plane_subgraph(view: TopologyView) -> nx.MultiGraph:
    """Return a view restricted to `link_role == "data_plane"` edges.

    Most solver questions (paths, capacity, latency) operate on the
    forwarding plane, not control-plane overlays (iBGP, TWAMP probes).
    """
    h: nx.MultiGraph = view.graph.edge_subgraph(
        [(u, v, k) for u, v, k, role in view.graph.edges(keys=True, data="link_role")
         if role == "data_plane"]
    ).copy()
    return h
