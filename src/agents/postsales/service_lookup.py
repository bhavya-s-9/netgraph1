"""Look up an existing customer service by id.

Reads `data/manifest/services.json` (produced by Phase 0 BSS). v3 swap is the
production BSS read API. Returns the fields the post-sales agent needs to
reason about changes: current path, bandwidth, class, endpoints, customer.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_MANIFEST = Path(__file__).resolve().parents[3] / "data" / "manifest" / "services.json"


@dataclass(frozen=True, slots=True)
class ServiceRecord:
    id: str
    customer_id: str
    service_class: str
    commercial_tier: str
    bandwidth_gbps: float
    endpoint_a_pop: str
    endpoint_b_pop: str
    service_path: tuple[str, ...]
    path_link_ids: tuple[str, ...]
    monthly_recurring_charge_eur: float
    contracted_sla: dict[str, Any]
    overlay_class: str | None
    tenant_id: str = "default"


@dataclass
class _Loader:
    path: Path = _MANIFEST
    _index: dict[str, ServiceRecord] = field(default_factory=dict)
    _mtime: float | None = None

    def load(self) -> dict[str, ServiceRecord]:
        if not self.path.exists():
            return self._index
        mtime = self.path.stat().st_mtime
        if self._index and self._mtime == mtime:
            return self._index
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        records = raw if isinstance(raw, list) else raw.get("services", [])
        # `service_path` in the BSS manifest is a list of [device, interface]
        # pairs. We derive link_ids by joining each consecutive device pair
        # against the topology graph, MATCHING ON THE BSS-PROVISIONED
        # INTERFACE (interface names are unique per device, so a hit picks the
        # actual link the service was provisioned on). Only fall back to the
        # cheapest data-plane parallel edge when the interface does not match
        # any edge — keeps the path_link_ids faithful to the BSS record so
        # downstream lock/blast-radius/maintenance checks target the real link.
        from src.solver.graph import topology

        view = topology()
        g = view.graph

        def _pick_link(u: str, v: str, u_iface: str | None) -> str | None:
            if not g.has_node(u) or not g.has_node(v) or not g.has_edge(u, v):
                return None
            best: tuple[float, str] | None = None
            for _key, attrs in g[u][v].items():
                if attrs.get("link_role") != "data_plane":
                    continue
                lid = str(attrs.get("link_id", ""))
                if not lid:
                    continue
                if u_iface and u_iface in (
                    attrs.get("a_interface"), attrs.get("b_interface"),
                ):
                    return lid
                metric = float(attrs.get("isis_metric", 1))
                if best is None or metric < best[0]:
                    best = (metric, lid)
            return best[1] if best is not None else None

        def _derive_link_ids(seq: Any) -> tuple[str, ...]:
            if not isinstance(seq, list):
                return ()
            hops: list[tuple[str, str | None]] = []
            for item in seq:
                if isinstance(item, list) and item:
                    dev = str(item[0])
                    iface = str(item[1]) if len(item) > 1 and item[1] else None
                    hops.append((dev, iface))
                elif isinstance(item, str):
                    hops.append((item, None))
            ids: list[str] = []
            for i in range(len(hops) - 1):
                (u, u_iface), (v, _) = hops[i], hops[i + 1]
                lid = _pick_link(u, v, u_iface)
                if lid is not None:
                    ids.append(lid)
            return tuple(ids)

        out: dict[str, ServiceRecord] = {}
        for r in records:
            sid = r.get("id")
            if not sid:
                continue
            seq = r.get("service_path") or ()
            devices_only: tuple[str, ...] = tuple(
                str(item[0]) if isinstance(item, list) and item else str(item)
                for item in seq
                if (isinstance(item, list) and item) or isinstance(item, str)
            )
            out[str(sid)] = ServiceRecord(
                id=str(sid),
                customer_id=str(r.get("customer_id", "")),
                service_class=str(r.get("service_class", "standard")),
                commercial_tier=str(r.get("commercial_tier", "standard")),
                bandwidth_gbps=float(r.get("bandwidth_gbps", 0)),
                endpoint_a_pop=str(r.get("endpoint_a_pop", "")),
                endpoint_b_pop=str(r.get("endpoint_b_pop", "")),
                service_path=devices_only,
                path_link_ids=_derive_link_ids(seq),
                monthly_recurring_charge_eur=float(r.get("monthly_recurring_charge_eur", 0)),
                contracted_sla=r.get("contracted_sla") or {},
                overlay_class=r.get("overlay_class"),
                tenant_id=str(r.get("tenant_id", "default")),
            )
        self._index = out
        self._mtime = mtime
        return self._index

    def reset(self) -> None:
        self._index = {}
        self._mtime = None


_LOADER = _Loader()


def get_service(service_id: str) -> ServiceRecord | None:
    return _LOADER.load().get(service_id)


def reset_cache() -> None:
    _LOADER.reset()
