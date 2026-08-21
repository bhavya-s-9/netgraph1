"""Role taxonomy + per-tier device policy + vendor pool.

v2 critique-driven overhaul:
- Split PE → PE_VPN + PE_INTERNET (blast-radius separation, real OBS pattern).
- Add ASBR (AS-border / Internet-border routers — AS5511 boundary).
- Add DDOS_SCRUB (Arbor/NETSCOUT/Akamai Prolexic scrubbing nodes).
- Add TWAMP_PROBE (active-test probe nodes — feeds Service Health Prober).
- Add BRANCH_CE (customer-side branch routers, multi-site anchors).
- Add OPTICAL_ROADM (Ciena DWDM presence — was missing entirely).
- Fix FW_VNF: Palo Alto VNE driven by panorama, Cisco FW driven by NSO.
- Fix SDWAN_HUB: Cisco Viptela only (vmanage cannot manage Nokia).
- Rebalance vendor mix: P routers Cisco 75 / Juniper 15 / Nokia 10;
  PE 55/30/15 (Juniper MX heavier in PE than P).
- Reduce DC fabric slice from 16 to 6 (real OBS has ~6-8 own DCs).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

VendorId = Literal[
    "cisco_iosxe",
    "cisco_iosxr",
    "nokia_sros",
    "juniper_junos",
    "palo_alto",        # firewall vendor
    "fortinet",         # firewall vendor
    "ciena_waveserver", # optical DWDM
    "arbor",            # DDoS scrubbing
    "thousandeyes",     # active-test probes
    "cisco_meraki",     # branch CE at Standard tier (Meraki MX)
    "cisco_cedge",      # Catalyst SD-WAN edge (cEdge)
]

Role = Literal[
    "P",                 # backbone provider router
    "RR",                # route reflector
    "ASBR",              # AS-border / Internet-border router
    "PE_VPN",            # MPLS L3VPN provider edge
    "PE_INTERNET",       # Internet-facing PE
    "CE",                # operator-managed customer edge inside POP
    "BRANCH_CE",         # customer-site branch CE (off-POP)
    "AGG_SW",            # aggregation switch
    "LEAF",              # DC fabric leaf
    "SPINE",             # DC fabric spine
    "MGMT_SW",
    "FW_VNF",
    "DDOS_SCRUB",
    "TWAMP_PROBE",
    "OPTICAL_ROADM",
    "SDWAN_EDGE",
    "SDWAN_HUB",
    "VCPE",
]

ALL_ROLES: Final[tuple[Role, ...]] = (
    "P", "RR", "ASBR",
    "PE_VPN", "PE_INTERNET", "CE", "BRANCH_CE",
    "AGG_SW", "LEAF", "SPINE", "MGMT_SW",
    "FW_VNF", "DDOS_SCRUB", "TWAMP_PROBE", "OPTICAL_ROADM",
    "SDWAN_EDGE", "SDWAN_HUB", "VCPE",
)

VendorController = Literal["nso", "vmanage", "direct_netconf", "panorama", "wavelogic"]


@dataclass(frozen=True, slots=True)
class RoleSpec:
    role: Role
    count_min: int
    count_max: int
    vendors: tuple[VendorId, ...]
    vendor_weights: tuple[int, ...] | None = None
    vendor_controller: VendorController = "nso"
    management_role: Literal["in_scope", "read_only"] = "in_scope"

    def __post_init__(self) -> None:
        if self.count_min < 0 or self.count_max < self.count_min:
            raise ValueError(f"bad count range for {self.role}")
        if not self.vendors:
            raise ValueError(f"empty vendor pool for {self.role}")
        if self.vendor_weights is not None and len(self.vendor_weights) != len(self.vendors):
            raise ValueError(f"vendor_weights length mismatch for {self.role}")


# Tier 1 backbone (12 sites). Carries OBS AS5511 backbone.
# Tier-1 POPs also host customer-facing PEs because anchor customers (Auralis,
# EuroPharma, etc.) terminate at major financial-hub POPs.
TIER1_POLICY: Final[tuple[RoleSpec, ...]] = (
    # Customer-facing PE_VPN even at Tier-1 — anchors terminate here.
    RoleSpec("PE_VPN", 3, 5, ("cisco_iosxe", "juniper_junos", "nokia_sros"),
             vendor_weights=(55, 30, 15)),
    RoleSpec("PE_INTERNET", 2, 3, ("cisco_iosxe", "juniper_junos"),
             vendor_weights=(6, 4)),
    # Cisco-heavy IP core (ASR9k/NCS5500/NCS5700 territory).
    RoleSpec("P", 4, 6, ("cisco_iosxr", "juniper_junos", "nokia_sros"),
             vendor_weights=(75, 15, 10)),
    RoleSpec("RR", 2, 3, ("cisco_iosxr", "juniper_junos"),
             vendor_weights=(7, 3)),
    # AS-border routers — Internet peering boundary
    RoleSpec("ASBR", 2, 3, ("cisco_iosxr", "juniper_junos"),
             vendor_weights=(6, 4)),
    # DDoS scrubbers — sit between peering edge and core
    RoleSpec("DDOS_SCRUB", 1, 2, ("arbor",), vendor_controller="direct_netconf"),
    # Active-test probes
    RoleSpec("TWAMP_PROBE", 1, 2, ("thousandeyes",), vendor_controller="direct_netconf"),
    # Optical ROADM presence — Ciena DWDM at every Tier-1
    RoleSpec("OPTICAL_ROADM", 2, 3, ("ciena_waveserver",), vendor_controller="wavelogic"),
    RoleSpec("MGMT_SW", 2, 3, ("cisco_iosxe",)),
)

# Tier 2 metro (44 sites). PE split + branch CE management + SD-WAN.
TIER2_POLICY: Final[tuple[RoleSpec, ...]] = (
    # VPN PE — MPLS L3VPN customer-facing
    RoleSpec("PE_VPN", 4, 6, ("cisco_iosxe", "juniper_junos", "nokia_sros"),
             vendor_weights=(55, 30, 15)),
    # Internet PE — public-internet-facing, blast-radius separation
    RoleSpec("PE_INTERNET", 2, 3, ("cisco_iosxe", "juniper_junos"),
             vendor_weights=(6, 4)),
    # Operator-managed CE inside POP
    RoleSpec("CE", 12, 18, ("cisco_iosxe",)),
    # Aggregation
    RoleSpec("AGG_SW", 4, 6, ("cisco_iosxe",)),
    RoleSpec("MGMT_SW", 2, 3, ("cisco_iosxe",)),
    # Firewall VNE — Palo Alto with panorama controller
    RoleSpec("FW_VNF", 1, 2, ("palo_alto",), vendor_controller="panorama"),
    # Active-test probes at Tier-2 too (for end-to-end SLA measurement)
    RoleSpec("TWAMP_PROBE", 1, 1, ("thousandeyes",), vendor_controller="direct_netconf"),
    # vCPE pool
    RoleSpec("VCPE", 4, 8, ("cisco_iosxe",)),
    # SD-WAN hub — Cisco Viptela only (vmanage cannot manage Nokia)
    RoleSpec("SDWAN_HUB", 1, 2, ("cisco_iosxe",), vendor_controller="vmanage"),
)

# DC fabric — applied only to the largest 6 Tier-2 sites (real OBS has 6-8 own DCs).
DCFABRIC_POLICY: Final[tuple[RoleSpec, ...]] = (
    RoleSpec("LEAF", 8, 12, ("cisco_iosxe", "cisco_iosxr"),
             vendor_weights=(6, 4)),
    RoleSpec("SPINE", 2, 4, ("cisco_iosxr",)),
)

DCFABRIC_TIER2_SLICE: Final[int] = 6  # was 16; OBS has ~6-8 own DCs

# Hard-coded DC POP IDs — only these Tier-2 sites host an own-DC fabric.
DC_POPS: Final[frozenset[str]] = frozenset(
    {"AMS", "FRA", "MIL", "MUN", "DUB", "VIE"}
)


def policy_for_tier(tier: int) -> tuple[RoleSpec, ...]:
    if tier == 1:
        return TIER1_POLICY
    if tier == 2:
        return TIER2_POLICY
    raise ValueError(f"unknown tier: {tier!r}")


VENDOR_PRNG_LABEL: Final[dict[VendorId, str]] = {
    "cisco_iosxe":      "devices.cisco_iosxe",
    "cisco_iosxr":      "devices.cisco_iosxr",
    "nokia_sros":       "devices.nokia_sros",
    "juniper_junos":    "devices.juniper_junos",
    "palo_alto":        "devices.palo_alto",
    "fortinet":         "devices.fortinet",
    "ciena_waveserver": "devices.ciena_waveserver",
    "arbor":            "devices.arbor",
    "thousandeyes":     "devices.thousandeyes",
    "cisco_meraki":     "devices.cisco_meraki",
    "cisco_cedge":      "devices.cisco_cedge",
}


__all__ = [
    "ALL_ROLES",
    "DCFABRIC_POLICY",
    "DCFABRIC_TIER2_SLICE",
    "DC_POPS",
    "Role",
    "RoleSpec",
    "TIER1_POLICY",
    "TIER2_POLICY",
    "VENDOR_PRNG_LABEL",
    "VendorController",
    "VendorId",
    "policy_for_tier",
]
