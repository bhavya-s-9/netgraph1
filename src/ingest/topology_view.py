"""Read-only topology graph for the correlator's cluster scope.

Per Iter 3 decision #2 (NetoAI-style graph proximity, no site restriction)
the correlator needs to ask "are devices A and B within N hops of each
other?". This module abstracts the lookup so the correlator stays
storage-agnostic.

Sources, in priority order:
1. **In-process sim registry** when the ingest pipeline runs inside the
   same Python process as sim (tests + single-process dev).
2. **Postgres `links` table** at runtime — the topology mirror persisted
   by `src/sim/topology/persist.py`.
3. **Hand-supplied test fake** via `set_topology_view`.

The graph is rebuilt lazily on first use and cached. `invalidate()` is
called on topology regeneration.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from src.common.logging import logger


@dataclass(slots=True)
class _GraphCache:
    edges: dict[str, set[str]] = field(default_factory=dict)
    built: bool = False


class TopologyView:
    """Adjacency graph over device hostnames."""

    def __init__(self) -> None:
        self._cache = _GraphCache()
        self._lock = threading.RLock()
        self._loader: Callable[[], Iterable[tuple[str, str]]] | None = None

    def set_loader(
        self, loader: Callable[[], Iterable[tuple[str, str]]]
    ) -> None:
        """Install an edge-loader. Loader returns an iterable of
        (device_a, device_b) pairs. Invalidates any cached graph."""
        with self._lock:
            self._loader = loader
            self._cache = _GraphCache()

    def invalidate(self) -> None:
        with self._lock:
            self._cache = _GraphCache()

    def _ensure_built(self) -> None:
        with self._lock:
            if self._cache.built:
                return
            edges: dict[str, set[str]] = {}
            try:
                pairs: Iterable[tuple[str, str]] = (
                    _try_load_from_sim_registry()
                    if self._loader is None
                    else self._loader()
                )
                for a, b in pairs:
                    edges.setdefault(a, set()).add(b)
                    edges.setdefault(b, set()).add(a)
            except Exception:
                # H31: catch all failures so the correlator keeps running.
                # An empty graph means alarms won't be merged by proximity
                # (only by same-device), which is safe degraded behaviour.
                logger.bind(process="ingest").warning(
                    "topology view build failed — using empty graph",
                    exc_info=True,
                )
            self._cache = _GraphCache(edges=edges, built=True)

    def neighbours(self, hostname: str, *, depth: int = 1) -> set[str]:
        """Return hosts within `depth` graph hops (excluding `hostname`)."""
        self._ensure_built()
        if hostname not in self._cache.edges:
            return set()
        visited: set[str] = {hostname}
        frontier: set[str] = {hostname}
        for _ in range(depth):
            nxt: set[str] = set()
            for node in frontier:
                for nb in self._cache.edges.get(node, ()):
                    if nb not in visited:
                        visited.add(nb)
                        nxt.add(nb)
            frontier = nxt
        return visited - {hostname}

    def within_hops(self, a: str, b: str, *, depth: int) -> bool:
        """True when device `b` lies within `depth` hops of `a`."""
        if a == b:
            return True
        return b in self.neighbours(a, depth=depth)


def _try_load_from_sim_registry() -> list[tuple[str, str]]:
    """Best-effort: read links from sim's in-process state."""
    try:
        from src.sim.state import get_state
    except Exception:  # H31: ImportError + any other import-time failure
        return []
    state = get_state()
    if state is None:
        return []
    return [(link.device_a, link.device_b) for link in state.topology.links]


_VIEW: TopologyView | None = None


def get_topology_view() -> TopologyView:
    global _VIEW
    if _VIEW is None:
        _VIEW = TopologyView()
    return _VIEW


def reset_topology_view() -> None:
    global _VIEW
    _VIEW = None


def set_topology_view_loader(
    loader: Callable[[], Iterable[tuple[str, str]]],
) -> None:
    """Public helper for tests / runtime to install an edge loader."""
    get_topology_view().set_loader(loader)


__all__ = [
    "TopologyView",
    "get_topology_view",
    "reset_topology_view",
    "set_topology_view_loader",
]
