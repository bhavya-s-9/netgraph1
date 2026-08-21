"""BRANCH_CE instantiation — BSS layer, NOT topology layer.

This module owns the boundary between OBS-owned POPs (which the topology
builder generates) and customer-owned branch sites (which are off-POP).

Critique fix:
- BRANCH_CE devices get synthetic site_id (BRANCH-cust-XXX-CC-NN) — distinct
  from any OBS POP, so queries like "list devices at PAR" don't return
  customer branch CEs mixed in with backbone routers.
- branch_location_country + homes_to_pop are stored on the device.
- Vendor mix expanded: cisco_iosxe + cisco_meraki + cisco_cedge weighted by
  customer tier (Standard tier favours Meraki; Business+Premium favours cEdge).
- mgmt_ip distinct from loopback_ip.
"""

from __future__ import annotations

import random
from dataclasses import asdict

from src.sim.bss.branch_sites import BranchSite, all_branch_sites
from src.sim.topology.builder import make_branch_ce_link
from src.sim.topology.ip_plan import IpAllocator
from src.sim.topology.models import TopoDevice, TopoLink, Topology
from src.twin.store.local_incumbents import for_country


def _pick_branch_vendor(tier: str, rng: random.Random) -> str:
    """Tier-weighted vendor pick for branch CEs."""
    if tier == "standard":
        # Standard tier: Meraki MX dominant, cEdge minority, iosxe fallback.
        return rng.choices(
            ["cisco_meraki", "cisco_cedge", "cisco_iosxe"],
            weights=[60, 25, 15], k=1,
        )[0]
    # Business / Premium: cEdge dominant.
    return rng.choices(
        ["cisco_cedge", "cisco_iosxe", "cisco_meraki"],
        weights=[55, 30, 15], k=1,
    )[0]


def generate_branch_ces(
    topology: Topology, customer_tier_lookup: dict[str, str],
    seed: int = 42, device_counter_start: int = 50_000,
    link_counter_start: int = 100_000,
) -> tuple[list[TopoDevice], list[TopoLink], int, int]:
    """Instantiate BRANCH_CE devices + local-loop links.

    Returns (devices, links, next_device_counter, next_link_counter).
    Pure-ish — takes a Topology and produces additions; doesn't mutate.

    `customer_tier_lookup`: map of customer_id → tier ('premium'/'business'/'standard')
    so we can pick the right CE vendor.
    """
    rng = random.Random(seed)
    ip = IpAllocator()
    devices_by_site: dict[str, list[TopoDevice]] = {}
    for d in topology.devices:
        devices_by_site.setdefault(d.site_id, []).append(d)

    new_devices: list[TopoDevice] = []
    new_links: list[TopoLink] = []
    device_counter = device_counter_start
    link_counter = link_counter_start

    for bs in all_branch_sites():
        inc = for_country(bs.country)
        if inc is None:
            continue
        pop_devs = devices_by_site.get(bs.nearest_pop, [])
        pe_vpns = [d for d in pop_devs if d.role == "PE_VPN"]
        if not pe_vpns:
            continue
        tier = customer_tier_lookup.get(bs.customer_id, "business")
        for i in range(bs.count):
            host = f"BRANCH-{bs.customer_id}-{bs.country}-{i + 1:02d}"
            synthetic_site = f"BRANCH-{bs.customer_id}-{bs.country}-{i + 1:02d}"
            vendor = _pick_branch_vendor(tier, rng)
            branch_dev = TopoDevice(
                hostname=host,
                site_id=synthetic_site,
                role="BRANCH_CE",
                vendor=vendor,  # type: ignore[arg-type]
                vendor_controller="nso",
                management_role="in_scope",
                mgmt_ip=ip.mgmt(device_counter % 256, device_counter & 0xFF),
                mgmt_ipv6=ip.mgmt_v6(device_counter % 256, device_counter & 0xFF),
                loopback_ip=ip.loopback(device_counter + 50_000),
                loopback_ipv6=ip.loopback_v6(device_counter + 50_000),
                branch_location_country=bs.country,
                homes_to_pop=bs.nearest_pop,
            )
            new_devices.append(branch_dev)
            device_counter += 1
            chosen_pes = rng.sample(pe_vpns, min(2, len(pe_vpns)))
            for pe in chosen_pes:
                new_links.append(make_branch_ce_link(
                    branch_dev, pe, ip, link_counter,
                ))
                link_counter += 1
    return new_devices, new_links, device_counter, link_counter


def integrate_branches_into_topology(
    topology: Topology, customer_tier_lookup: dict[str, str], seed: int = 42,
) -> Topology:
    """Return a new Topology with BRANCH_CE devices + local-loops merged in."""
    branches, branch_links, _, _ = generate_branch_ces(
        topology, customer_tier_lookup, seed=seed,
    )
    return Topology(
        devices=topology.devices + tuple(branches),
        links=topology.links + tuple(branch_links),
        seed=topology.seed,
    )


__all__ = [
    "generate_branch_ces",
    "integrate_branches_into_topology",
]
