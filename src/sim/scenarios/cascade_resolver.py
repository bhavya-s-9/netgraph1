"""Cascade target resolver.

Per `docs_netgraph/02-cascade_resolution.md`. Maps symbolic targets like
`bgp_peers_over_link` to concrete (device, interface) tuples by querying
the runtime DeviceRegistry + topology graph.

Iter 2 ships the structural selectors (`primary`, `same_site`, `connected[N]`,
`all_interfaces`, `interfaces_on_linecard`, `triggered_interface`,
`clients_on_wavelength`, `vnf_interfaces`, `all_bgp_neighbors`,
`bgp_peers_over_link`, `ospf_neighbors_*`, `isis_neighbors_*`,
`ingress_interfaces`). Selectors that depend on populated MPLS LSP tables
or service-path inventory (`lsp_head_ends`, `mpls_traversing_devices`,
`services_traversing`, `customers_affected`, `slice_members`) return an
empty list with a debug log — those wire up in Iter 3/4 when the upstream
data exists.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.common.errors import UnknownSelectorError
from src.common.logging import logger
from src.sim.device_registry import Device, DeviceRegistry
from src.sim.path_engine import neighbours as graph_neighbours
from src.sim.state import get_state


@dataclass(frozen=True, slots=True)
class TargetEndpoint:
    """One cascade target — device + optional interface."""

    device: str
    interface: str | None = None


CONNECTED_N_RE = re.compile(r"^connected\[(\d+)\]$")

# All selector names understood by `resolve()`. Used by the catalogue linter
# (loader.py `_lint_catalogue`) to catch typos at startup rather than at
# fault-injection time.
KNOWN_SELECTORS: frozenset[str] = frozenset({
    "primary",
    "connected",
    "same_site",
    "all_interfaces",
    "triggered_interface",
    "interfaces_on_linecard",
    "vnf_interfaces",
    "clients_on_wavelength",
    "ingress_interfaces",
    "all_bgp_neighbors",
    "bgp_peers",
    "bgp_peers_over_link",
    "bgp_peers_via_linecard",
    "ospf_neighbors",
    "ospf_neighbors_on_interface",
    "ospf_neighbors_via_linecard",
    "isis_neighbors",
    "isis_neighbors_on_interface",
    "ldp_peers",
    "lsp_head_ends",
    "mpls_traversing_devices",
    "lsps_using_ldp_peer",
    "lsps_signaled_by_rsvp",
    "co_routed_lsps",
    "services_traversing",
    "customers_affected",
    "slice_members",
    "slices_via_upf",
    "vnfs_on_hypervisor",
    "all_smf_instances",
    "chassis_linecards",
})


def is_known_selector(selector: str) -> bool:
    """Return True if selector is handled by resolve() without raising."""
    return selector in KNOWN_SELECTORS or bool(CONNECTED_N_RE.match(selector))


# Caps per `02-cascade_resolution.md` "Cascade depth limits".
MAX_TARGETS_PER_STEP = 200
MAX_TOTAL_TARGETS = 1000


def _cap(targets: list[TargetEndpoint], log_ctx: str) -> list[TargetEndpoint]:
    if len(targets) > MAX_TARGETS_PER_STEP:
        log = logger.bind(process="sim")
        log.info(
            "cascade target sampling",
            selector=log_ctx,
            total=len(targets),
            sampled=MAX_TARGETS_PER_STEP,
        )
        return sorted(targets, key=lambda t: (t.device, t.interface or ""))[:MAX_TARGETS_PER_STEP]
    return targets


def resolve(
    selector: str,
    *,
    primary_device: str,
    primary_interface: str | None,
    registry: DeviceRegistry,
) -> list[TargetEndpoint]:
    """Expand a symbolic selector into concrete endpoints."""
    if selector == "primary":
        return [TargetEndpoint(primary_device, primary_interface)]

    match = CONNECTED_N_RE.match(selector)
    if selector == "connected" or match:
        depth = int(match.group(1)) if match else 1
        state = get_state()
        if state is None:
            return []
        from src.sim.path_engine import build_graph

        graph = build_graph(state.topology.links)
        hosts = graph_neighbours(graph, primary_device, depth=depth)
        return _cap([TargetEndpoint(h) for h in hosts], selector)

    if selector == "same_site":
        primary = registry.get(primary_device)
        if primary is None:
            return []
        out = [
            TargetEndpoint(d.hostname)
            for d in registry.by_site(primary.site_id)
            if d.hostname != primary_device
        ]
        return _cap(out, selector)

    if selector == "all_interfaces":
        device = registry.get(primary_device)
        if device is None:
            return []
        return [
            TargetEndpoint(primary_device, name) for name in device.interfaces
        ]

    if selector == "triggered_interface":
        if primary_interface is None:
            return []
        return [TargetEndpoint(primary_device, primary_interface)]

    if selector == "interfaces_on_linecard":
        # We don't model linecard-to-interface grouping yet; approximate as
        # all interfaces on the device (Iter 4 will add the slot mapping).
        return resolve(
            "all_interfaces",
            primary_device=primary_device,
            primary_interface=primary_interface,
            registry=registry,
        )

    if selector == "vnf_interfaces":
        return resolve(
            "all_interfaces",
            primary_device=primary_device,
            primary_interface=primary_interface,
            registry=registry,
        )

    if selector == "clients_on_wavelength":
        device = registry.get(primary_device)
        if device is None:
            return []
        out_wave: list[TargetEndpoint] = []
        for iface in device.interfaces.values():
            if iface.peer_device and iface.link_type == "optical":
                out_wave.append(TargetEndpoint(iface.peer_device, iface.peer_interface))
        return _cap(out_wave, selector)

    if selector == "ingress_interfaces":
        device = registry.get(primary_device)
        if device is None:
            return []
        out2 = [
            TargetEndpoint(primary_device, name)
            for name, iface in device.interfaces.items()
            if iface.link_type in ("service", "metro", "aggregation")
        ]
        return _cap(out2, selector)

    if selector == "all_bgp_neighbors":
        device = registry.get(primary_device)
        if device is None:
            return []
        # Bootstrap doesn't populate bgp_neighbors yet (Iter 3); fall back
        # to physically-connected devices that could be BGP peers.
        out3: list[TargetEndpoint] = []
        for iface in device.interfaces.values():
            if iface.peer_device and iface.link_type in (
                "backbone", "metro", "ibgp_rr", "service"
            ):
                out3.append(TargetEndpoint(iface.peer_device, iface.peer_interface))
        return _cap(out3, selector)

    if selector in (
        "bgp_peers",
        "bgp_peers_over_link",
        "ospf_neighbors",
        "ospf_neighbors_on_interface",
        "ospf_neighbors_via_linecard",
        "isis_neighbors",
        "isis_neighbors_on_interface",
        "ldp_peers",
        "bgp_peers_via_linecard",
    ):
        # Adjacency tables populated by Iter 3 Ingest pipeline. Until then,
        # fall back to physical peers over the affected interface(s).
        device = registry.get(primary_device)
        if device is None:
            return []
        out4: list[TargetEndpoint] = []
        if primary_interface is not None:
            iface_lookup = device.interfaces.get(primary_interface)
            if iface_lookup and iface_lookup.peer_device:
                out4.append(
                    TargetEndpoint(iface_lookup.peer_device, iface_lookup.peer_interface)
                )
        else:
            for iface_state in device.interfaces.values():
                if iface_state.peer_device and iface_state.link_type in (
                    "backbone", "metro", "ibgp_rr", "service"
                ):
                    out4.append(
                        TargetEndpoint(iface_state.peer_device, iface_state.peer_interface)
                    )
        return _cap(out4, selector)

    if selector in (
        "lsp_head_ends",
        "mpls_traversing_devices",
        "lsps_using_ldp_peer",
        "lsps_signaled_by_rsvp",
        "co_routed_lsps",
        "services_traversing",
        "customers_affected",
        "slice_members",
        "slices_via_upf",
        "vnfs_on_hypervisor",
        "all_smf_instances",
        "chassis_linecards",
    ):
        # Wired in Iter 3/4 once MPLS LSPs + service paths + slice membership
        # tables exist. Empty for now — fault still injects on `primary`.
        logger.bind(process="sim").debug(
            "selector not yet implemented; cascade step skipped",
            selector=selector,
        )
        return []

    raise UnknownSelectorError(selector)


def resolve_all(
    fault: object,                      # avoid circular import
    *,
    primary_device: str,
    primary_interface: str | None,
    registry: DeviceRegistry,
) -> list[tuple[object, list[TargetEndpoint]]]:
    """Walk every cascade step of a fault and resolve targets.

    Returns a list of (step, targets) tuples. Caller schedules the
    `step.delay_ms` per docs_netgraph/02-cascade_resolution.md.
    """
    cascade = getattr(fault, "cascade", ())
    out: list[tuple[object, list[TargetEndpoint]]] = []
    total = 0
    for step in cascade:
        targets = resolve(
            step.target,
            primary_device=primary_device,
            primary_interface=primary_interface,
            registry=registry,
        )
        if total + len(targets) > MAX_TOTAL_TARGETS:
            targets = targets[: MAX_TOTAL_TARGETS - total]
        total += len(targets)
        out.append((step, targets))
        if total >= MAX_TOTAL_TARGETS:
            break
    return out


# Suppress unused-import on Device (kept for downstream typing).
_ = Device

__all__ = [
    "KNOWN_SELECTORS",
    "MAX_TARGETS_PER_STEP",
    "MAX_TOTAL_TARGETS",
    "TargetEndpoint",
    "is_known_selector",
    "resolve",
    "resolve_all",
]
