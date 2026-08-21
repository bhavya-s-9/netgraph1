"""Enumerate ways to satisfy a post-sales change request.

The post-sales agent's first turn presents a ranked list of options; the
operator picks one, the second turn elaborates, the third executes.

Supported change kinds:
  bandwidth_upgrade — increase demand_gbps on the same path or migrate to one that fits.
  bandwidth_downgrade — reduce demand_gbps (frees capacity).
  path_swap — keep bandwidth, move to an alternate path (e.g. for maintenance).
  add_diversity — introduce SRLG-disjoint backup path.
  carrier_migration — move off a specific carrier onto an allowed alternative.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Literal

import networkx as nx

from src.agents.postsales.service_lookup import ServiceRecord, get_service
from src.solver.capacity_book import book as default_book
from src.solver.disjoint import srlg_disjoint_pairs
from src.solver.graph import topology
from src.solver.kshortest import (
    Path as SolverPath,
)
from src.solver.kshortest import (
    k_shortest_feasible,
)

ChangeKind = Literal[
    "bandwidth_upgrade",
    "bandwidth_downgrade",
    "path_swap",
    "add_diversity",
    "carrier_migration",
]


@dataclass(frozen=True, slots=True)
class ChangeOption:
    option_id: str
    kind: ChangeKind
    summary: str
    feasible: bool
    requires_maintenance_window: bool
    requires_two_person_approval: bool   # backbone-affecting -> True
    estimated_downtime_seconds: int
    estimated_blast_radius: int           # services touched by the affected links
    new_path_link_ids: tuple[str, ...]
    backup_path_link_ids: tuple[str, ...] = ()
    carriers_after: tuple[str, ...] = ()
    new_bandwidth_gbps: float | None = None
    rationale: str = ""
    binding_constraints: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ChangeRequest:
    service_id: str
    kind: ChangeKind
    target_bandwidth_gbps: float | None = None
    forbidden_carriers: frozenset[str] = field(default_factory=frozenset)
    operator: str | None = None


@dataclass(frozen=True, slots=True)
class OptionsResult:
    service_id: str
    request_kind: ChangeKind
    current_bandwidth_gbps: float
    current_path_link_ids: tuple[str, ...]
    options: tuple[ChangeOption, ...]


def _two_person_required(service: ServiceRecord) -> bool:
    """Commercially significant tier → two-person approval gate.
    BSS tiers are {standard, business, premium}; premium and business are
    revenue-critical so backbone-affecting work on them requires two approvers."""
    return service.commercial_tier in ("premium", "business")


def _blast_radius_estimate(
    link_ids: tuple[str, ...], *, exclude_service_id: str | None = None
) -> int:
    """Approximate count of OTHER services sharing any of the listed links.
    The service being changed is excluded — its own links overlap with itself."""
    from src.agents.postsales.service_lookup import _LOADER

    target = set(link_ids)
    if not target:
        return 0
    count = 0
    for s in _LOADER.load().values():
        if exclude_service_id is not None and s.id == exclude_service_id:
            continue
        if target.intersection(s.path_link_ids):
            count += 1
    return count


def _path_to_link_ids(p: SolverPath) -> tuple[str, ...]:
    return tuple(s.link_id for s in p.segments)


def _path_carriers(p: SolverPath) -> tuple[str, ...]:
    return tuple(sorted({s.carrier_id for s in p.segments if s.carrier_id}))


def _route_endpoints(
    g: nx.MultiGraph, service: ServiceRecord,
) -> tuple[str, str] | None:
    """Resolve the (src_device, dst_device) for solver routing.

    BSS records `endpoint_a_pop = "PAR"` but the graph has hostnames like
    `PAR-PE_VPN-01`. The service's own `service_path` already lists the
    real first/last devices it was provisioned on, so use those when
    present. Falls back to picking ANY PE device at the POP if not.
    Returns None if neither side resolves — the caller treats that as no
    feasible route (rather than crashing the solver with a missing node).
    """
    src = dst = None
    if service.service_path:
        a, b = service.service_path[0], service.service_path[-1]
        if g.has_node(a):
            src = a
        if g.has_node(b):
            dst = b
    if src is None:
        src = _any_pe_at_pop(g, service.endpoint_a_pop)
    if dst is None:
        dst = _any_pe_at_pop(g, service.endpoint_b_pop)
    if src is None or dst is None or src == dst:
        return None
    return src, dst


def _any_pe_at_pop(g: nx.MultiGraph, pop_code: str) -> str | None:
    """Return any PE device hostname whose POP prefix matches `pop_code`.
    Device hostnames follow `{POP}-{ROLE}-{NN}` so a prefix match on the
    POP code picks up valid PEs without needing a separate index."""
    if not pop_code:
        return None
    prefix = f"{pop_code}-PE_"
    for node in g.nodes():
        s = str(node)
        if s.startswith(prefix):
            return s
    return None


def _current_path_still_feasible(
    g: nx.MultiGraph,
    service: ServiceRecord,
    new_bandwidth_gbps: float,
) -> tuple[bool, tuple[str, ...]]:
    """Is the current path adequate for the new bandwidth?

    The current path is already known — re-routing via solve_feasibility
    would need device-level endpoints, which the BSS records as POP codes.
    Instead we walk the recorded link_ids directly and check the bottleneck
    against the global CapacityBook commitments.
    """
    if not service.path_link_ids:
        return False, ("no_current_path_recorded",)
    target = set(service.path_link_ids)
    cb = default_book()
    bottleneck_gbps: float | None = None
    matched = 0
    for _u, _v, attrs in g.edges(data=True):
        lid = str(attrs.get("link_id", ""))
        if lid not in target:
            continue
        matched += 1
        cap = float(attrs.get("capacity_gbps", 0.0))
        committed = cb.committed_total_all_tenants(lid)
        # The service's existing booking is part of `committed` — add it back
        # because we're asking "can we re-book the new amount?" not "is there
        # extra headroom on top of the current booking?".
        headroom = cap - committed + service.bandwidth_gbps
        if bottleneck_gbps is None or headroom < bottleneck_gbps:
            bottleneck_gbps = headroom
    if matched == 0 or bottleneck_gbps is None:
        return False, ("current_path_links_not_in_topology",)
    if bottleneck_gbps < new_bandwidth_gbps:
        return False, (
            f"bottleneck_{bottleneck_gbps:.1f}G_below_{new_bandwidth_gbps:.1f}G",
        )
    return True, ()


def _enumerate_alternative_paths(
    g: nx.MultiGraph,
    service: ServiceRecord,
    target_bandwidth_gbps: float,
    k: int = 3,
) -> list[SolverPath]:
    endpoints = _route_endpoints(g, service)
    if endpoints is None:
        return []
    src, dst = endpoints
    paths = k_shortest_feasible(
        g,
        src,
        dst,
        k=k,
        demand_gbps=target_bandwidth_gbps,
    )
    # Drop options that ARE the current path (or near-clones of it). The
    # operator asked for an alternative — gauge similarity against the new
    # path's own length, not the current path's, so a shorter alt that
    # happens to be a subset of the current path is kept.
    current = set(service.path_link_ids)
    out: list[SolverPath] = []
    for p in paths:
        new = set(_path_to_link_ids(p))
        if not new:
            continue
        shared = new & current
        # An alternative whose links are >=90% the same set as the current
        # path is effectively the current path. Use the NEW path's length as
        # denominator so a strict-subset alternative survives.
        if current and len(shared) / len(new) >= 0.9 and new <= current:
            continue
        out.append(p)
    return out


def _option_id(
    *, service_id: str, kind: ChangeKind, link_ids: tuple[str, ...],
    backup_link_ids: tuple[str, ...] = (), bandwidth_gbps: float | None = None,
    salt: str = "",
) -> str:
    """Deterministic id — same (service, kind, paths, bw) gives same id, so a
    re-enumeration on Turn 2/3 produces the same option_id Turn 1 emitted."""
    parts = [
        service_id,
        kind,
        ",".join(link_ids),
        ",".join(backup_link_ids),
        str(bandwidth_gbps),
        salt,
    ]
    h = hashlib.sha256("|".join(parts).encode("utf-8"))
    return f"opt-{h.hexdigest()[:10]}"


# ───────────────────────────── enumerators ─────────────────────────────────────


def _enumerate_bandwidth_upgrade(
    service: ServiceRecord, target_gbps: float
) -> list[ChangeOption]:
    g = topology().graph
    options: list[ChangeOption] = []

    feasible_current, binding = _current_path_still_feasible(g, service, target_gbps)
    if feasible_current:
        options.append(ChangeOption(
            option_id=_option_id(
                service_id=service.id, kind="bandwidth_upgrade",
                link_ids=service.path_link_ids, bandwidth_gbps=target_gbps,
            ),
            kind="bandwidth_upgrade",
            summary=(
                f"Upgrade bandwidth in-place on the current path "
                f"({service.bandwidth_gbps:g} → {target_gbps:g} Gbps). "
                "No path change; capacity available."
            ),
            feasible=True,
            requires_maintenance_window=False,
            requires_two_person_approval=_two_person_required(service),
            estimated_downtime_seconds=0,
            estimated_blast_radius=_blast_radius_estimate(
                service.path_link_ids, exclude_service_id=service.id,
            ),
            new_path_link_ids=service.path_link_ids,
            carriers_after=(),
            new_bandwidth_gbps=target_gbps,
            rationale="current_path_has_headroom",
        ))

    alternatives = _enumerate_alternative_paths(g, service, target_gbps, k=2)
    for alt in alternatives:
        alt_links = _path_to_link_ids(alt)
        options.append(ChangeOption(
            option_id=_option_id(
                service_id=service.id, kind="bandwidth_upgrade",
                link_ids=alt_links, bandwidth_gbps=target_gbps,
            ),
            kind="bandwidth_upgrade",
            summary=(
                f"Migrate service to alternative path "
                f"({len(alt.nodes)} hops, {alt.total_latency_ms:.1f} ms, "
                f"{alt.bottleneck_gbps:.0f} Gbps bottleneck) at {target_gbps:g} Gbps."
            ),
            feasible=True,
            requires_maintenance_window=True,
            requires_two_person_approval=_two_person_required(service),
            estimated_downtime_seconds=30,
            estimated_blast_radius=_blast_radius_estimate(
                alt_links, exclude_service_id=service.id,
            ),
            new_path_link_ids=alt_links,
            carriers_after=_path_carriers(alt),
            new_bandwidth_gbps=target_gbps,
            rationale="alternate_path_with_required_capacity",
        ))

    if not options:
        options.append(ChangeOption(
            option_id=_option_id(
                service_id=service.id, kind="bandwidth_upgrade",
                link_ids=(), bandwidth_gbps=target_gbps, salt="infeasible",
            ),
            kind="bandwidth_upgrade",
            summary=(
                f"Upgrade to {target_gbps:g} Gbps NOT feasible on any path "
                "between these endpoints."
            ),
            feasible=False,
            requires_maintenance_window=False,
            requires_two_person_approval=False,
            estimated_downtime_seconds=0,
            estimated_blast_radius=0,
            new_path_link_ids=(),
            new_bandwidth_gbps=target_gbps,
            rationale="no_path_satisfies_demand",
            binding_constraints=binding,
        ))
    return options


def _enumerate_bandwidth_downgrade(
    service: ServiceRecord, target_gbps: float
) -> list[ChangeOption]:
    if target_gbps >= service.bandwidth_gbps:
        return []
    return [ChangeOption(
        option_id=_option_id(
            service_id=service.id, kind="bandwidth_downgrade",
            link_ids=service.path_link_ids, bandwidth_gbps=target_gbps,
        ),
        kind="bandwidth_downgrade",
        summary=(
            f"Reduce bandwidth in-place ({service.bandwidth_gbps:g} → "
            f"{target_gbps:g} Gbps). Frees {service.bandwidth_gbps - target_gbps:g} "
            "Gbps on the current path."
        ),
        feasible=True,
        requires_maintenance_window=False,
        requires_two_person_approval=False,
        estimated_downtime_seconds=0,
        estimated_blast_radius=0,
        new_path_link_ids=service.path_link_ids,
        new_bandwidth_gbps=target_gbps,
        rationale="downgrade_releases_capacity",
    )]


def _enumerate_path_swap(service: ServiceRecord) -> list[ChangeOption]:
    g = topology().graph
    alternatives = _enumerate_alternative_paths(g, service, service.bandwidth_gbps, k=3)
    out: list[ChangeOption] = []
    for alt in alternatives:
        alt_links = _path_to_link_ids(alt)
        out.append(ChangeOption(
            option_id=_option_id(
                service_id=service.id, kind="path_swap",
                link_ids=alt_links, bandwidth_gbps=service.bandwidth_gbps,
            ),
            kind="path_swap",
            summary=(
                f"Swap onto alternate path: {len(alt.nodes)} hops, "
                f"{alt.total_latency_ms:.1f} ms latency, "
                f"{alt.bottleneck_gbps:.0f} Gbps bottleneck."
            ),
            feasible=True,
            requires_maintenance_window=True,
            requires_two_person_approval=_two_person_required(service),
            estimated_downtime_seconds=30,
            estimated_blast_radius=_blast_radius_estimate(
                alt_links, exclude_service_id=service.id,
            ),
            new_path_link_ids=alt_links,
            carriers_after=_path_carriers(alt),
            new_bandwidth_gbps=service.bandwidth_gbps,
            rationale="operator_requested_swap",
        ))
    return out


def _enumerate_add_diversity(service: ServiceRecord) -> list[ChangeOption]:
    g = topology().graph
    endpoints = _route_endpoints(g, service)
    if endpoints is None:
        return [ChangeOption(
            option_id=_option_id(
                service_id=service.id, kind="add_diversity",
                link_ids=(), salt="no_endpoints",
            ),
            kind="add_diversity",
            summary="Cannot resolve service endpoints on the topology graph.",
            feasible=False,
            requires_maintenance_window=False,
            requires_two_person_approval=False,
            estimated_downtime_seconds=0,
            estimated_blast_radius=0,
            new_path_link_ids=(),
            rationale="endpoints_not_in_graph",
            binding_constraints=("endpoints_unresolved",),
        )]
    src, dst = endpoints
    pair = srlg_disjoint_pairs(g, src, dst)
    if pair.primary is None or pair.backup is None:
        return [ChangeOption(
            option_id=_option_id(
                service_id=service.id, kind="add_diversity",
                link_ids=(), salt="no_disjoint",
            ),
            kind="add_diversity",
            summary="No SRLG-disjoint backup path available for this corridor.",
            feasible=False,
            requires_maintenance_window=False,
            requires_two_person_approval=False,
            estimated_downtime_seconds=0,
            estimated_blast_radius=0,
            new_path_link_ids=(),
            rationale="no_disjoint_alternative",
            binding_constraints=("no_srlg_disjoint_pair",),
        )]
    primary_links = _path_to_link_ids(pair.primary)
    backup_links = _path_to_link_ids(pair.backup)
    return [ChangeOption(
        option_id=_option_id(
            service_id=service.id, kind="add_diversity",
            link_ids=primary_links, backup_link_ids=backup_links,
            bandwidth_gbps=service.bandwidth_gbps,
        ),
        kind="add_diversity",
        summary=(
            f"Add SRLG-disjoint backup path "
            f"({len(pair.backup.nodes)} hops, "
            f"{pair.backup.total_latency_ms:.1f} ms). "
            "Primary path unchanged."
        ),
        feasible=pair.srlg_disjoint,
        requires_maintenance_window=False,
        # Adding a backup leaves the primary untouched — no two-person gate.
        requires_two_person_approval=False,
        estimated_downtime_seconds=0,
        estimated_blast_radius=_blast_radius_estimate(
            backup_links, exclude_service_id=service.id,
        ),
        new_path_link_ids=primary_links,
        backup_path_link_ids=backup_links,
        carriers_after=_path_carriers(pair.backup),
        new_bandwidth_gbps=service.bandwidth_gbps,
        rationale=(
            "srlg_disjoint" if pair.srlg_disjoint
            else f"only edge-disjoint available; shared SRLGs {pair.shared_srlgs}"
        ),
    )]


def _enumerate_carrier_migration(
    service: ServiceRecord, forbidden: frozenset[str]
) -> list[ChangeOption]:
    if not forbidden:
        # Explain instead of returning silent empty — the caller most likely
        # forgot to pass `forbidden_carriers`.
        return [ChangeOption(
            option_id=_option_id(
                service_id=service.id, kind="carrier_migration",
                link_ids=(), salt="missing_forbidden",
            ),
            kind="carrier_migration",
            summary=(
                "carrier_migration requires `forbidden_carriers` — list the "
                "carrier(s) you want to move off."
            ),
            feasible=False,
            requires_maintenance_window=False,
            requires_two_person_approval=False,
            estimated_downtime_seconds=0,
            estimated_blast_radius=0,
            new_path_link_ids=(),
            rationale="missing_forbidden_carriers",
            binding_constraints=("forbidden_carriers_required",),
        )]
    g = topology().graph
    endpoints = _route_endpoints(g, service)
    if endpoints is None:
        return [ChangeOption(
            option_id=_option_id(
                service_id=service.id, kind="carrier_migration",
                link_ids=(), salt="no_endpoints",
            ),
            kind="carrier_migration",
            summary="Cannot resolve service endpoints on the topology graph.",
            feasible=False,
            requires_maintenance_window=False,
            requires_two_person_approval=False,
            estimated_downtime_seconds=0,
            estimated_blast_radius=0,
            new_path_link_ids=(),
            rationale="endpoints_not_in_graph",
            binding_constraints=("endpoints_unresolved",),
        )]
    src, dst = endpoints
    paths = k_shortest_feasible(
        g,
        src,
        dst,
        k=3,
        demand_gbps=service.bandwidth_gbps,
        forbidden_carriers=forbidden,
    )
    out: list[ChangeOption] = []
    for alt in paths:
        alt_links = _path_to_link_ids(alt)
        out.append(ChangeOption(
            option_id=_option_id(
                service_id=service.id, kind="carrier_migration",
                link_ids=alt_links, bandwidth_gbps=service.bandwidth_gbps,
                salt="|".join(sorted(forbidden)),
            ),
            kind="carrier_migration",
            summary=(
                f"Migrate off carriers {sorted(forbidden)} onto "
                f"{list(_path_carriers(alt))}. "
                f"{len(alt.nodes)} hops, {alt.total_latency_ms:.1f} ms."
            ),
            feasible=True,
            requires_maintenance_window=True,
            requires_two_person_approval=_two_person_required(service),
            estimated_downtime_seconds=60,
            estimated_blast_radius=_blast_radius_estimate(
                alt_links, exclude_service_id=service.id,
            ),
            new_path_link_ids=alt_links,
            carriers_after=_path_carriers(alt),
            new_bandwidth_gbps=service.bandwidth_gbps,
            rationale=f"avoids_carriers_{sorted(forbidden)}",
        ))
    if not out:
        out.append(ChangeOption(
            option_id=_option_id(
                service_id=service.id, kind="carrier_migration",
                link_ids=(), salt="no_alt:" + "|".join(sorted(forbidden)),
            ),
            kind="carrier_migration",
            summary=(
                f"No path avoiding carriers {sorted(forbidden)} exists at "
                f"the current bandwidth."
            ),
            feasible=False,
            requires_maintenance_window=False,
            requires_two_person_approval=False,
            estimated_downtime_seconds=0,
            estimated_blast_radius=0,
            new_path_link_ids=(),
            rationale="no_alternative_carrier_path",
        ))
    return out


# ───────────────────────────── public entrypoints ──────────────────────────────


def enumerate_options(request: ChangeRequest) -> OptionsResult:
    """Top-level enumerator. Routes to the per-kind worker."""
    service = get_service(request.service_id)
    if service is None:
        return OptionsResult(
            service_id=request.service_id,
            request_kind=request.kind,
            current_bandwidth_gbps=0,
            current_path_link_ids=(),
            options=(),
        )
    target = request.target_bandwidth_gbps or service.bandwidth_gbps
    if request.kind == "bandwidth_upgrade":
        options = _enumerate_bandwidth_upgrade(service, target)
    elif request.kind == "bandwidth_downgrade":
        options = _enumerate_bandwidth_downgrade(service, target)
    elif request.kind == "path_swap":
        options = _enumerate_path_swap(service)
    elif request.kind == "add_diversity":
        options = _enumerate_add_diversity(service)
    elif request.kind == "carrier_migration":
        options = _enumerate_carrier_migration(service, request.forbidden_carriers)
    else:
        options = []
    return OptionsResult(
        service_id=service.id,
        request_kind=request.kind,
        current_bandwidth_gbps=service.bandwidth_gbps,
        current_path_link_ids=service.path_link_ids,
        options=tuple(options),
    )


def detail_option(
    request: ChangeRequest, option_id: str
) -> tuple[ChangeOption | None, OptionsResult]:
    """Re-enumerate and return the option matching `option_id`.

    Option ids are deterministic — they're a SHA-256 over
    (service_id, kind, link_ids, backup_link_ids, bandwidth_gbps[, salt]) —
    so a re-enumeration with the same request reproduces the same ids
    Turn 1 emitted, and Turn 2/3 can address an option by id."""
    result = enumerate_options(request)
    for opt in result.options:
        if opt.option_id == option_id:
            return opt, result
    return None, result


def option_to_dict(opt: ChangeOption) -> dict[str, Any]:
    return {
        "option_id": opt.option_id,
        "kind": opt.kind,
        "summary": opt.summary,
        "feasible": opt.feasible,
        "requires_maintenance_window": opt.requires_maintenance_window,
        "requires_two_person_approval": opt.requires_two_person_approval,
        "estimated_downtime_seconds": opt.estimated_downtime_seconds,
        "estimated_blast_radius": opt.estimated_blast_radius,
        "new_path_link_ids": list(opt.new_path_link_ids),
        "backup_path_link_ids": list(opt.backup_path_link_ids),
        "carriers_after": list(opt.carriers_after),
        "new_bandwidth_gbps": opt.new_bandwidth_gbps,
        "rationale": opt.rationale,
        "binding_constraints": list(opt.binding_constraints),
    }


def result_to_dict(res: OptionsResult) -> dict[str, Any]:
    return {
        "service_id": res.service_id,
        "request_kind": res.request_kind,
        "current_bandwidth_gbps": res.current_bandwidth_gbps,
        "current_path_link_ids": list(res.current_path_link_ids),
        "n_options": len(res.options),
        "options": [option_to_dict(o) for o in res.options],
    }
