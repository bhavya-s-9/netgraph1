"""Deterministic what-if engine.

Loads a snapshot of the live graph from Neo4j once per query (so
concurrent what-ifs don't trample each other), applies the mutation
list to a NetworkX in-memory copy, recomputes shortest paths + capacity
checks, returns structured impact.

Per `06-algorithm_notes.md` § "What-if subgraph mutation":

    1. Clone affected subgraph
    2. Apply each mutation
    3. Recompute paths for all services touching the subgraph
    4. Identify broken services
    5. Compute alternates
    6. Aggregate customer/revenue/SLA impact
    7. Return structured result (LLM narration deferred to Iter 6)
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

import networkx as nx

from src.common.logging import logger
from src.twin.store import get_store
from src.twin.whatif.mutations import Mutation

# Capacity-headroom thresholds — same defaults as the cluster bands in
# `06-algorithm_notes.md` § Capacity forecasting.
HEADROOM_WARN_PCT = 70.0
HEADROOM_BREACH_PCT = 85.0


@dataclass(slots=True)
class LinkView:
    a: str
    b: str
    link_type: str
    bandwidth_gbps: float
    isis_metric: int
    ospf_cost: int
    oper_status: str
    utilization_pct: float = 0.0
    # SR/FlexAlgo + latency fields (Decision 2, 2026-06-01).
    latency_ms: float | None = None
    sr_policy_id: str | None = None
    flex_algo_id: int = 128


@dataclass(slots=True)
class DeviceView:
    hostname: str
    role: str
    site: str
    region: str
    oper_status: str


@dataclass(slots=True)
class ImpactReport:
    """Result of one what-if call."""

    mutations: list[dict[str, Any]] = field(default_factory=list)
    broken_paths: list[dict[str, Any]] = field(default_factory=list)
    rerouted_paths: list[dict[str, Any]] = field(default_factory=list)
    capacity_warnings: list[dict[str, Any]] = field(default_factory=list)
    affected_devices: list[str] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class WhatIfEngine:
    """Stateless engine — load → mutate → recompute → report."""

    async def evaluate(
        self,
        mutations: list[Mutation],
        *,
        tenant_id: str | None = None,
    ) -> ImpactReport:
        graph, devices, links = await self._load(tenant_id=tenant_id)
        # Apply each mutation; mutations may flip nodes/edges, add new
        # nodes/edges, or trigger service-provisioning queries.
        report = ImpactReport(mutations=[m.model_dump(exclude_none=True) for m in mutations])
        # H25: apply structural mutations first so service_provisioning
        # queries see the fully-mutated graph, not a partial snapshot.
        for m in mutations:
            if m.kind != "service_provisioning":
                self._apply(m, graph, devices, links, report)
        for m in mutations:
            if m.kind == "service_provisioning":
                self._apply(m, graph, devices, links, report)
        self._summarise(report, graph, devices)
        return report

    async def _load(
        self, *, tenant_id: str | None,
    ) -> tuple[nx.Graph, dict[str, DeviceView], dict[tuple[str, str], LinkView]]:
        store = get_store()
        graph: nx.Graph = nx.Graph()
        devices: dict[str, DeviceView] = {}
        links: dict[tuple[str, str], LinkView] = {}
        # Pull every device + links.
        for d in await store.list_devices(tenant_id=tenant_id, limit=10_000):
            view = DeviceView(
                hostname=str(d.get("hostname")),
                role=str(d.get("role", "")),
                site=str(d.get("site", "")),
                region=str(d.get("region", "")),
                oper_status=str(d.get("oper_status", "UP")),
            )
            devices[view.hostname] = view
            graph.add_node(view.hostname, **asdict(view))
        # Aggregate links query — one tenant-scoped scan with edge dedup
        # at the DB. Earlier code looped per device and issued an
        # `await store.links_of(host)` each iteration; on a 1000-device
        # fleet that's 1000 round-trips per /what-if call.
        for link in await store.list_all_links(
            tenant_id=tenant_id, limit=50_000,
        ):
            a_host = str(link.get("device_a") or "")
            b_host = str(link.get("device_b") or "")
            if not a_host or not b_host or a_host == b_host:
                continue
            if a_host not in devices or b_host not in devices:
                logger.bind(process="twin").debug(
                    "whatif: skipping link — peer not in tenant device list",
                    device_a=a_host, device_b=b_host,
                )
                continue
            key = _edge_key(a_host, b_host)
            if key in links:
                continue
            lat_raw = link.get("latency_ms")
            lv = LinkView(
                a=key[0], b=key[1],
                link_type=str(link.get("link_type", "")),
                bandwidth_gbps=float(link.get("bandwidth_gbps") or 0.0),
                isis_metric=int(link.get("isis_metric") or 100),
                ospf_cost=int(link.get("ospf_cost") or 100),
                oper_status=str(link.get("oper_status", "UP")),
                utilization_pct=float(link.get("utilization_pct") or 0.0),
                latency_ms=float(lat_raw) if lat_raw is not None else None,
                sr_policy_id=(
                    str(link["sr_policy_id"])
                    if link.get("sr_policy_id") is not None else None
                ),
                flex_algo_id=int(link.get("flex_algo_id") or 128),
            )
            links[key] = lv
            graph.add_edge(
                key[0], key[1],
                weight=lv.isis_metric,
                link_type=lv.link_type,
                bandwidth_gbps=lv.bandwidth_gbps,
                oper_status=lv.oper_status,
                utilization_pct=lv.utilization_pct,
                latency_ms=lv.latency_ms,
                sr_policy_id=lv.sr_policy_id,
                flex_algo_id=lv.flex_algo_id,
            )
        logger.bind(process="twin").debug(
            "what-if snapshot loaded", devices=len(devices), links=len(links),
        )
        return graph, devices, links

    def _apply(
        self,
        m: Mutation,
        graph: nx.Graph,
        devices: dict[str, DeviceView],
        links: dict[tuple[str, str], LinkView],
        report: ImpactReport,
    ) -> None:
        kind = m.kind
        if kind == "device_down":
            self._device_status(m.device, "DOWN", graph, devices, report)
        elif kind == "device_up":
            self._device_status(m.device, "UP", graph, devices, report)
        elif kind == "link_down":
            self._link_status(m.link_a, m.link_b, "DOWN", graph, links, report)
        elif kind == "link_up":
            self._link_status(m.link_a, m.link_b, "UP", graph, links, report)
        elif kind == "link_metric_change":
            self._link_metric(m.link_a, m.link_b, m.metric, graph, links, report)
        elif kind == "site_down":
            self._site_down(m.site_id, graph, devices, report)
        elif kind == "add_device":
            self._add_device(m, graph, devices, report)
        elif kind == "add_link":
            self._add_link(m, graph, links, report)
        elif kind == "link_upgrade":
            self._link_upgrade(m, graph, links, report)
        elif kind == "service_provisioning":
            self._service_provisioning(m, graph, links, report)

    # ---- mutation helpers ------------------------------------------

    def _device_status(
        self, device: str | None, status: str, graph: nx.Graph,
        devices: dict[str, DeviceView], report: ImpactReport,
    ) -> None:
        if device is None or device not in graph:
            return
        devices[device] = DeviceView(
            **{**asdict(devices[device]), "oper_status": status},
        )
        nx.set_node_attributes(graph, {device: {"oper_status": status}})
        report.affected_devices.append(device)
        if status == "DOWN":
            # Remove every edge so path recomputes skip it.
            for nb in list(graph.neighbors(device)):
                graph.edges[device, nb]["oper_status"] = "DOWN"
                graph.edges[device, nb]["weight"] = float("inf")

    def _link_status(
        self, a: str | None, b: str | None, status: str,
        graph: nx.Graph, links: dict[tuple[str, str], LinkView],
        report: ImpactReport,
    ) -> None:
        if a is None or b is None or not graph.has_edge(a, b):
            return
        key = _edge_key(a, b)
        if key in links:
            links[key] = LinkView(
                **{**asdict(links[key]), "oper_status": status},
            )
        graph.edges[a, b]["oper_status"] = status
        graph.edges[a, b]["weight"] = (
            float("inf") if status == "DOWN" else links[key].isis_metric
        )

    def _link_metric(
        self, a: str | None, b: str | None, metric: int | None,
        graph: nx.Graph, links: dict[tuple[str, str], LinkView],
        report: ImpactReport,
    ) -> None:
        if a is None or b is None or metric is None or not graph.has_edge(a, b):
            return
        key = _edge_key(a, b)
        if key in links:
            links[key] = LinkView(**{**asdict(links[key]), "isis_metric": metric})
        graph.edges[a, b]["weight"] = metric

    def _site_down(
        self, site_id: str | None, graph: nx.Graph,
        devices: dict[str, DeviceView], report: ImpactReport,
    ) -> None:
        if site_id is None:
            return
        for host, dev in devices.items():
            if dev.site == site_id:
                self._device_status(host, "DOWN", graph, devices, report)

    def _add_device(
        self, m: Mutation, graph: nx.Graph,
        devices: dict[str, DeviceView], report: ImpactReport,
    ) -> None:
        host = m.device
        site = m.site_id
        role = m.new_role
        if not host or host in devices or not site or not role:
            return
        view = DeviceView(
            hostname=host, role=role, site=site, region="",
            oper_status="UP",
        )
        devices[host] = view
        graph.add_node(host, **asdict(view))
        report.affected_devices.append(host)

    def _add_link(
        self, m: Mutation, graph: nx.Graph,
        links: dict[tuple[str, str], LinkView], report: ImpactReport,
    ) -> None:
        a, b = m.link_a, m.link_b
        if a is None or b is None or graph.has_edge(a, b):
            return
        bw = m.new_bandwidth_gbps or 100.0
        link_type = m.new_link_type or "backbone"
        # H26: persist SR/FlexAlgo/latency attrs so routing-mode filters see them.
        lat = m.latency_ms
        sr_pol = m.sr_policy_id
        fa_id = m.flex_algo_id if m.flex_algo_id is not None else 128
        key = _edge_key(a, b)
        links[key] = LinkView(
            a=key[0], b=key[1], link_type=link_type, bandwidth_gbps=bw,
            isis_metric=100, ospf_cost=100, oper_status="UP",
            latency_ms=lat, sr_policy_id=sr_pol, flex_algo_id=fa_id,
        )
        graph.add_edge(
            a, b, weight=100, link_type=link_type, bandwidth_gbps=bw,
            oper_status="UP", utilization_pct=0.0,
            latency_ms=lat, sr_policy_id=sr_pol, flex_algo_id=fa_id,
        )

    def _link_upgrade(
        self, m: Mutation, graph: nx.Graph,
        links: dict[tuple[str, str], LinkView], report: ImpactReport,
    ) -> None:
        a, b = m.link_a, m.link_b
        if a is None or b is None or not graph.has_edge(a, b):
            return
        new_bw = m.new_bandwidth_gbps
        if new_bw is None:
            return
        key = _edge_key(a, b)
        if key in links:
            cur = links[key]
            links[key] = LinkView(
                **{**asdict(cur), "bandwidth_gbps": new_bw},
            )
        graph.edges[a, b]["bandwidth_gbps"] = new_bw

    def _service_provisioning(
        self, m: Mutation, graph: nx.Graph,
        links: dict[tuple[str, str], LinkView], report: ImpactReport,
    ) -> None:
        """Capacity sell query: 'can I sell N Gbps A→B without upgrading?'

        Honours `routing_mode` (Decision 2, 2026-06-01):
        - "isis" / None : weighted by `isis_metric` (default)
        - "sr_policy"   : only traverse edges with a non-null sr_policy_id
        - "flex_algo"   : only traverse edges on `m.flex_algo_id`
        """
        src = m.service_src
        dst = m.service_dst
        bw = m.requested_bandwidth_gbps or 1.0
        if src is None or dst is None or src not in graph or dst not in graph:
            return
        search_graph = _filtered_graph_for_routing_mode(
            graph, m.routing_mode, m.flex_algo_id
        )
        try:
            path = nx.shortest_path(
                search_graph, source=src, target=dst, weight="weight"
            )
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            report.broken_paths.append({
                "service_src": src, "service_dst": dst,
                "reason": "no_path_available",
                "routing_mode": m.routing_mode or "isis",
            })
            return
        hops = list(zip(path, path[1:], strict=False))
        headroom: list[dict[str, Any]] = []
        feasible = True
        for u, v in hops:
            key = _edge_key(u, v)
            lv = links.get(key)
            if lv is None:
                continue
            current_used = lv.bandwidth_gbps * lv.utilization_pct / 100.0
            available = max(0.0, lv.bandwidth_gbps - current_used)
            post_util = (
                (current_used + bw) / lv.bandwidth_gbps * 100.0
                if lv.bandwidth_gbps > 0 else math.inf
            )
            entry = {
                "from": u, "to": v,
                "bandwidth_gbps": lv.bandwidth_gbps,
                "current_util_pct": lv.utilization_pct,
                "available_gbps": round(available, 2),
                "post_provisioning_util_pct": round(post_util, 1),
                "breach": post_util >= HEADROOM_BREACH_PCT,
            }
            if entry["breach"]:
                feasible = False
            headroom.append(entry)
        report.rerouted_paths.append({
            "service_src": src,
            "service_dst": dst,
            "requested_gbps": bw,
            "routing_mode": m.routing_mode or "isis",
            "path": path,
            "feasible_without_upgrade": feasible,
            "headroom_per_hop": headroom,
        })

    # ---- summarise -------------------------------------------------

    def _summarise(
        self, report: ImpactReport, graph: nx.Graph,
        devices: dict[str, DeviceView],
    ) -> None:
        down_devices = [h for h, d in devices.items() if d.oper_status == "DOWN"]
        capacity_warnings = []
        for u, v, data in graph.edges(data=True):
            if data.get("oper_status") == "DOWN":
                continue
            util = float(data.get("utilization_pct") or 0.0)
            if util >= HEADROOM_WARN_PCT:
                capacity_warnings.append({
                    "from": u, "to": v, "util_pct": util,
                    "bandwidth_gbps": data.get("bandwidth_gbps"),
                    "level": "breach" if util >= HEADROOM_BREACH_PCT else "warn",
                })
        report.capacity_warnings = capacity_warnings
        report.summary = {
            "devices_down": len(down_devices),
            "broken_paths": len(report.broken_paths),
            "rerouted_paths": len(report.rerouted_paths),
            "capacity_warnings": len(capacity_warnings),
        }


def _edge_key(a: str, b: str) -> tuple[str, str]:
    """Order-independent edge id."""
    return (a, b) if a <= b else (b, a)


def _filtered_graph_for_routing_mode(
    graph: nx.Graph,
    routing_mode: str | None,
    flex_algo_id: int,
) -> nx.Graph:
    """Return a NetworkX subgraph view filtered to the requested routing mode.

    - "isis" / None : return the input graph unchanged.
    - "sr_policy"   : drop edges with sr_policy_id == None.
    - "flex_algo"   : drop edges whose flex_algo_id != flex_algo_id arg.

    Uses `nx.subgraph_view` (cheap; no copy). Per Decision 2 (2026-06-01).
    """
    if routing_mode is None or routing_mode == "isis":
        # H18: return a read-only subgraph view so _service_provisioning
        # can't accidentally mutate the live graph via the search_graph ref.
        return nx.subgraph_view(graph, filter_edge=lambda u, v: True)
    if routing_mode == "sr_policy":
        def _edge_ok(u: str, v: str) -> bool:
            data = graph.get_edge_data(u, v) or {}
            return data.get("sr_policy_id") is not None
        return nx.subgraph_view(graph, filter_edge=_edge_ok)
    if routing_mode == "flex_algo":
        def _edge_ok_fa(u: str, v: str) -> bool:
            data = graph.get_edge_data(u, v) or {}
            return int(data.get("flex_algo_id") or 128) == flex_algo_id
        return nx.subgraph_view(graph, filter_edge=_edge_ok_fa)
    raise ValueError(f"unknown routing_mode: {routing_mode!r}")


_ENGINE: WhatIfEngine | None = None


def get_engine() -> WhatIfEngine:
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = WhatIfEngine()
    return _ENGINE


def reset_engine() -> None:
    global _ENGINE
    _ENGINE = None


__all__ = [
    "HEADROOM_BREACH_PCT",
    "HEADROOM_WARN_PCT",
    "ImpactReport",
    "WhatIfEngine",
    "get_engine",
    "reset_engine",
]
