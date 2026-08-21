"""Subgraph filter — common predicate vocabulary for the rest of the solver.

Constraints supported in v2:
  - vendor in {...}      — keep only edges whose endpoints' vendor matches
  - vendor not in {...}
  - carrier in {...}     — keep only edges from those carriers
  - carrier not in {...}
  - country in {...}     — keep only edges whose endpoints are in those POPs' countries
  - max_latency_ms       — drop edges above this latency
  - min_capacity_gbps    — drop edges below this capacity
  - link_role            — keep edges with these roles (default: data_plane)
  - cost_band in {...}
  - transit_quality in {...}
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import networkx as nx


@dataclass
class SubgraphConstraints:
    vendor_in: frozenset[str] | None = None
    vendor_not_in: frozenset[str] | None = None
    carrier_in: frozenset[str] | None = None
    carrier_not_in: frozenset[str] | None = None
    country_in: frozenset[str] | None = None
    pop_in: frozenset[str] | None = None
    max_latency_ms: float | None = None
    min_capacity_gbps: float | None = None
    link_role_in: frozenset[str] = field(
        default_factory=lambda: frozenset({"data_plane"})
    )
    cost_band_in: frozenset[str] | None = None
    transit_quality_in: frozenset[str] | None = None


def _node_passes(attrs: dict[str, Any], c: SubgraphConstraints) -> bool:
    """Audit gap #10: honour `country_in`. The country is derived from the
    node's `branch_location_country` (BRANCH_CE devices) or the `site_id`
    POP code (for OBS-owned devices). When a caller asks for "EU only", any
    node outside the allowed countries must be filtered out.
    """
    checks = (
        (c.vendor_in, lambda s: attrs.get("vendor") in s),
        (c.vendor_not_in, lambda s: attrs.get("vendor") not in s),
        (c.pop_in, lambda s: attrs.get("site_id") in s),
        (c.country_in, lambda s: (
            attrs.get("branch_location_country") in s
            or _country_for_pop(attrs.get("site_id")) in s
        )),
    )
    return all(s is None or ok(s) for s, ok in checks)


# Minimal POP → country mapping for v2. v3 swap is the sites_v2.yaml join.
_POP_COUNTRY: dict[str, str] = {
    "PAR": "FR", "MAR": "FR", "LYS": "FR",
    "LON": "GB", "MAN": "GB", "DUB": "IE",
    "FRA": "DE", "MUN": "DE", "HAM": "DE",
    "AMS": "NL", "BRU": "BE",
    "MAD": "ES", "BAR": "ES", "LIS": "PT",
    "ROM": "IT", "MIL": "IT",
    "ZUR": "CH", "VIE": "AT", "WAW": "PL",
    "NYC": "US", "LAX": "US", "DAL": "US", "MIA": "US", "ATL": "US",
    "HKG": "HK", "SIN": "SG", "TYO": "JP", "SEO": "KR",
    "SYD": "AU", "MUM": "IN", "DEL": "IN",
    "JNB": "ZA", "CAI": "EG", "DXB": "AE",
}


def _country_for_pop(site_id: Any) -> str | None:
    if not isinstance(site_id, str):
        return None
    return _POP_COUNTRY.get(site_id)


def _edge_passes(attrs: dict[str, Any], c: SubgraphConstraints) -> bool:
    set_checks = (
        (c.link_role_in, lambda s: attrs.get("link_role") in s),
        (c.carrier_in, lambda s: attrs.get("carrier_id") in s),
        (c.carrier_not_in, lambda s: attrs.get("carrier_id") not in s),
        (c.cost_band_in, lambda s: attrs.get("cost_band") in s),
        (c.transit_quality_in, lambda s: attrs.get("transit_quality") in s),
    )
    for s, ok in set_checks:
        if s is not None and not ok(s):
            return False
    if c.max_latency_ms is not None:
        # Missing latency → cannot decide → DROP the edge, not silently
        # pass it (the old `.get("latency_ms", 0.0)` did the latter).
        lat = attrs.get("latency_ms")
        if lat is None or float(lat) > c.max_latency_ms:
            return False
    if c.min_capacity_gbps is not None:
        cap = attrs.get("capacity_gbps")
        # Missing capacity → cannot decide → DROP the edge (loader will
        # normally have rejected this at load time).
        if cap is None or float(cap) < c.min_capacity_gbps:
            return False
    return True


def subgraph_filter(g: nx.MultiGraph, constraints: SubgraphConstraints) -> nx.MultiGraph:
    h: nx.MultiGraph = nx.MultiGraph()
    for n, attrs in g.nodes(data=True):
        if _node_passes(attrs, constraints):
            h.add_node(n, **attrs)
    for u, v, key, attrs in g.edges(keys=True, data=True):
        if u not in h or v not in h:
            continue
        if not _edge_passes(attrs, constraints):
            continue
        h.add_edge(u, v, key=key, **attrs)
    return h


def constraints_from_dict(payload: dict[str, Any]) -> SubgraphConstraints:
    """Convenience: build a constraints object from a JSON-ish dict."""
    def _fz(x: Any) -> frozenset[str] | None:
        if x is None:
            return None
        if isinstance(x, str):
            return frozenset({x})
        if isinstance(x, Iterable):
            return frozenset(str(i) for i in x)
        return None

    return SubgraphConstraints(
        vendor_in=_fz(payload.get("vendor_in")),
        vendor_not_in=_fz(payload.get("vendor_not_in")),
        carrier_in=_fz(payload.get("carrier_in")),
        carrier_not_in=_fz(payload.get("carrier_not_in")),
        country_in=_fz(payload.get("country_in")),
        pop_in=_fz(payload.get("pop_in")),
        max_latency_ms=payload.get("max_latency_ms"),
        min_capacity_gbps=payload.get("min_capacity_gbps"),
        link_role_in=_fz(payload.get("link_role_in")) or frozenset({"data_plane"}),
        cost_band_in=_fz(payload.get("cost_band_in")),
        transit_quality_in=_fz(payload.get("transit_quality_in")),
    )
