"""Role taxonomy + per-tier device policy + vendor pool.

Source of truth: `docs_netgraph/01-topology_algorithms.md` ROLE_POLICY block
as rebalanced by ADR-0017. Targets the device-count table in
`docs_netgraph/01-network_plan.md` (~2140 named devices + ~700 SDWAN_EDGE).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

VendorId = Literal[
    "cisco_iosxe",
    "cisco_iosxr",
    "nokia_sros",
    "juniper_junos",
    "huawei_vrp",
    "ericsson",
]

Role = Literal[
    "P", "RR", "PE", "CE", "AGG_SW", "LEAF", "SPINE",
    "ROADM", "MGMT_SW", "FW_VNF",
    "SDWAN_EDGE", "SDWAN_HUB", "VCPE",
    "AMF", "SMF", "UPF", "NSSF", "AUSF", "UDM", "UDR", "PCF", "NRF",
]

ALL_ROLES: Final[tuple[Role, ...]] = (
    "P", "RR", "PE", "CE", "AGG_SW", "LEAF", "SPINE",
    "ROADM", "MGMT_SW", "FW_VNF",
    "SDWAN_EDGE", "SDWAN_HUB", "VCPE",
    "AMF", "SMF", "UPF", "NSSF", "AUSF", "UDM", "UDR", "PCF", "NRF",
)


@dataclass(frozen=True, slots=True)
class RoleSpec:
    """Per-role policy. count_min..count_max inclusive."""

    role: Role
    count_min: int
    count_max: int
    vendors: tuple[VendorId, ...]
    vendor_weights: tuple[int, ...] | None = None

    def __post_init__(self) -> None:
        if self.count_min < 0 or self.count_max < self.count_min:
            raise ValueError(f"bad count range for {self.role}")
        if not self.vendors:
            raise ValueError(f"empty vendor pool for {self.role}")
        if self.vendor_weights is not None and len(self.vendor_weights) != len(self.vendors):
            raise ValueError(f"vendor_weights length mismatch for {self.role}")


# Tier 1 backbone (10 sites).
TIER1_POLICY: Final[tuple[RoleSpec, ...]] = (
    RoleSpec("P", 4, 6, ("cisco_iosxr", "nokia_sros", "juniper_junos")),
    RoleSpec("RR", 2, 3, ("cisco_iosxr", "juniper_junos")),
    RoleSpec("ROADM", 3, 4, ("nokia_sros",)),
    RoleSpec("MGMT_SW", 2, 3, ("cisco_iosxe",)),
)

# Tier 2 metro (32 sites). Includes FW_VNF + VCPE + SDWAN_HUB per ADR-0017.
TIER2_POLICY: Final[tuple[RoleSpec, ...]] = (
    RoleSpec("PE", 5, 8,
             ("cisco_iosxe", "nokia_sros", "juniper_junos", "huawei_vrp")),
    RoleSpec("CE", 15, 22, ("cisco_iosxe", "huawei_vrp")),
    RoleSpec("AGG_SW", 5, 8, ("cisco_iosxe", "huawei_vrp")),
    RoleSpec("MGMT_SW", 2, 3, ("cisco_iosxe",)),
    RoleSpec("FW_VNF", 1, 2, ("cisco_iosxe",)),
    RoleSpec("VCPE", 5, 10, ("cisco_iosxe",)),
    RoleSpec("SDWAN_HUB", 1, 2, ("cisco_iosxe", "nokia_sros")),
)

# 5G core (8 sites).
FIVEG_POLICY: Final[tuple[RoleSpec, ...]] = (
    RoleSpec("AMF", 4, 6, ("ericsson",)),
    RoleSpec("SMF", 4, 6, ("ericsson",)),
    # Ericsson-only 5G per doc-consistency pass (2026-05-28).
    RoleSpec("UPF", 8, 12, ("ericsson",)),
    RoleSpec("NSSF", 2, 3, ("ericsson",)),
    RoleSpec("AUSF", 2, 3, ("ericsson",)),
    RoleSpec("UDM", 2, 3, ("ericsson",)),
    RoleSpec("PCF", 2, 3, ("ericsson",)),
    RoleSpec("NRF", 2, 2, ("ericsson",)),
    RoleSpec("UDR", 1, 2, ("ericsson",)),
)

# DC fabric. Applied at all 8 5G sites + first 16 Tier-2 sites by canonical
# city order (the "larger metros hosting VNFs" per 01-topology_types.md).
DCFABRIC_POLICY: Final[tuple[RoleSpec, ...]] = (
    RoleSpec("LEAF", 8, 12, ("cisco_iosxe", "cisco_iosxr")),
    RoleSpec("SPINE", 2, 4, ("cisco_iosxr",)),
)

DCFABRIC_TIER2_SLICE: Final[int] = 16  # how many Tier-2 sites get DC fabric


def policy_for_tier(tier: object) -> tuple[RoleSpec, ...]:
    if tier == 1:
        return TIER1_POLICY
    if tier == 2:
        return TIER2_POLICY
    if tier == "5g_core":
        return FIVEG_POLICY
    raise ValueError(f"unknown tier: {tier!r}")


VENDOR_PRNG_LABEL: Final[dict[VendorId, str]] = {
    "cisco_iosxe": "devices.cisco_iosxe",
    "cisco_iosxr": "devices.cisco_iosxr",
    "nokia_sros": "devices.nokia_sros",
    "juniper_junos": "devices.juniper_junos",
    "huawei_vrp": "devices.huawei_vrp",
    "ericsson": "devices.ericsson",
}


__all__ = [
    "ALL_ROLES",
    "DCFABRIC_POLICY",
    "DCFABRIC_TIER2_SLICE",
    "FIVEG_POLICY",
    "Role",
    "RoleSpec",
    "TIER1_POLICY",
    "TIER2_POLICY",
    "VENDOR_PRNG_LABEL",
    "VendorId",
    "policy_for_tier",
]
