"""Neo4j client skeleton — Phase 0 in-memory NetworkX-backed,
Phase 1 swap to real neo4j driver.

Topology lives here. Provides the queries the agents + solver need:
- device by hostname
- links by device
- shortest path
- k-shortest paths
- subgraph filter (constraints)
- neighbours within k hops
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import asdict, fields
from pathlib import Path

import networkx as nx

from src.sim.topology.models import Topology, TopoDevice, TopoLink
from src.twin.store.link_view import TopoLinkView, view_all

ROOT = Path(__file__).resolve().parents[3]
NEO_DATA_DIR = ROOT / "data" / "manifest" / "neo4j"
TOPOLOGY_MANIFEST = ROOT / "data" / "manifest" / "topology.json"


def _dataclass_from_dict(cls, payload: dict) -> object:
    """Filter payload to only fields the dataclass accepts.

    Bootstrap-time `asdict` can pick up fields that the current dataclass
    has since dropped (after a schema bump). Without filtering we'd hit
    TypeError on re-construct. Unknown fields are silently ignored, and
    extra defaults stay at their defaults.
    """
    known = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in payload.items() if k in known})


class Neo4jClient:
    """In-memory + JSON-on-disk backing. Phase 1 → real neo4j driver."""

    def __init__(self) -> None:
        self._topology: Topology | None = None
        self._graph: nx.MultiGraph = nx.MultiGraph()

    # ── Load ──
    def load_topology(self, topology: Topology) -> None:
        self._topology = topology
        g: nx.MultiGraph = nx.MultiGraph()
        for d in topology.devices:
            g.add_node(d.hostname, **asdict(d))
        for l in topology.links:
            g.add_edge(l.a, l.b, key=l.link_id, **asdict(l))
        self._graph = g
        NEO_DATA_DIR.mkdir(parents=True, exist_ok=True)
        (NEO_DATA_DIR / "devices.jsonl").write_text(
            "\n".join(json.dumps(asdict(d), default=str) for d in topology.devices),
            encoding="utf-8",
        )
        (NEO_DATA_DIR / "links.jsonl").write_text(
            "\n".join(json.dumps(asdict(l), default=str) for l in topology.links),
            encoding="utf-8",
        )

    # ── Reads ──
    @property
    def topology(self) -> Topology | None:
        return self._topology

    def get_device(self, hostname: str) -> TopoDevice | None:
        if self._topology is None:
            return None
        for d in self._topology.devices:
            if d.hostname == hostname:
                return d
        return None

    def list_devices(self, role: str | None = None, site_id: str | None = None) -> list[TopoDevice]:
        if self._topology is None:
            return []
        out = list(self._topology.devices)
        if role:
            out = [d for d in out if d.role == role]
        if site_id:
            out = [d for d in out if d.site_id == site_id]
        return out

    def list_links(
        self, link_type: str | None = None, link_role: str | None = None,
    ) -> list[TopoLink]:
        if self._topology is None:
            return []
        out = list(self._topology.links)
        if link_type:
            out = [l for l in out if l.link_type == link_type]
        if link_role:
            out = [l for l in out if l.link_role == link_role]
        return out

    def list_link_views(self) -> tuple[TopoLinkView, ...]:
        if self._topology is None:
            return ()
        return view_all(self._topology.links)

    def neighbours_of(self, hostname: str) -> list[str]:
        return list(self._graph.neighbors(hostname))

    def shortest_path(
        self, src: str, dst: str, weight: str = "isis_metric",
    ) -> list[str]:
        # Build a data-plane-only graph view for shortest path.
        data_plane = nx.Graph()
        for u, v, k, edata in self._graph.edges(keys=True, data=True):
            if edata.get("link_role") != "data_plane":
                continue
            metric = edata.get("isis_metric", 1)
            if data_plane.has_edge(u, v):
                if data_plane[u][v]["weight"] > metric:
                    data_plane[u][v]["weight"] = metric
            else:
                data_plane.add_edge(u, v, weight=metric)
        if src not in data_plane or dst not in data_plane:
            return []
        try:
            return nx.shortest_path(data_plane, source=src, target=dst, weight="weight")
        except nx.NetworkXNoPath:
            return []

    def k_shortest_paths(
        self, src: str, dst: str, k: int = 5, weight: str = "isis_metric",
    ) -> list[list[str]]:
        # Yen's algorithm via shortest_simple_paths.
        data_plane = nx.Graph()
        for u, v, _, edata in self._graph.edges(keys=True, data=True):
            if edata.get("link_role") != "data_plane":
                continue
            metric = edata.get("isis_metric", 1)
            if data_plane.has_edge(u, v):
                if data_plane[u][v]["weight"] > metric:
                    data_plane[u][v]["weight"] = metric
            else:
                data_plane.add_edge(u, v, weight=metric)
        if src not in data_plane or dst not in data_plane:
            return []
        try:
            paths_iter = nx.shortest_simple_paths(data_plane, src, dst, weight="weight")
        except nx.NetworkXNoPath:
            return []
        out: list[list[str]] = []
        for i, p in enumerate(paths_iter):
            if i >= k:
                break
            out.append(list(p))
        return out

    def ping(self) -> bool:
        return self._topology is not None

    def load_from_manifest(self, path: Path = TOPOLOGY_MANIFEST) -> bool:
        """Load topology from the bootstrap-produced topology.json on disk.

        Returns True if loading succeeded. Used by Twin's app lifespan so
        a fresh process picks up the same world the agents + solver see
        (which read from the same file via src.solver.graph).
        """
        if not path.exists():
            return False
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            devices = tuple(_dataclass_from_dict(TopoDevice, d) for d in payload["devices"])
            links = tuple(_dataclass_from_dict(TopoLink, l) for l in payload["links"])
            topology = Topology(devices=devices, links=links, seed=int(payload.get("seed", 0)))
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            return False
        self.load_topology(topology)
        return True


_GLOBAL: Neo4jClient | None = None


def client() -> Neo4jClient:
    global _GLOBAL
    if _GLOBAL is None:
        _GLOBAL = Neo4jClient()
    return _GLOBAL


def reset_client() -> None:
    global _GLOBAL
    _GLOBAL = None


__all__ = ["NEO_DATA_DIR", "Neo4jClient", "client", "reset_client"]
