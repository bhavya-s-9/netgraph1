"""Frozen models for topology snapshot.

v2 critique additions:
- ipv6 dual-stack fields (loopback_v6, mgmt_v6, p2p_v6 IPs).
- cable_system_id on TopoLink (separate from carrier — SLA root-cause needs this).
- transit_quality_class on carriers (Cogent commodity vs Telia premium).
- jitter_ms baseline on links.
- LinkRole separating data_plane / control_plane / measurement / service_injection.
- Stable link_id field on TopoLink for audit + maintenance ref.
- New link types: local_loop, carrier_ethernet, optical, fw_attach,
  sdwan_overlay, asbr_peering, twamp_probe, ddos_scrub_attach.
- branch_location_country + homes_to_pop on TopoDevice (BRANCH_CE off-POP support).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from src.sim.topology.roles import Role, VendorController, VendorId

LinkType = Literal[
    "backbone",
    "metro",
    "ibgp_rr",
    "aggregation",
    "service",
    "optical",
    "dcfabric",
    "sdwan_overlay",
    "fw_attach",
    "local_loop",
    "carrier_ethernet",
    "asbr_peering",
    "twamp_probe",
    "ddos_scrub_attach",
]

CarrierId = Literal[
    "orange",
    "telia",
    "lumen",
    "cogent",
    "ntt",
    "tata",
    "telxius",
    "sparkle",
    "zayo",                       # US metro fibre
    "gcx",                        # India backhaul (GCX/Reliance)
    "hgc",                        # HK
    "liquid_intelligent",         # Africa
    "pccw_global",                # PCCW APAC
    "verizon_partner_solutions",  # VPS
]

CostBand = Literal["low", "mid", "high"]
TransitQuality = Literal["premium", "standard", "commodity"]

CableSystemId = Literal[
    # EMEA-EMEA / EMEA-Africa / EMEA-APAC subsea
    "sea_me_we_4", "sea_me_we_5", "sea_me_we_6",
    "imewe", "aae_1", "peace", "med_net", "tat_14", "marea", "dunant",
    "fa_1", "asia_america_gateway",
    "japan_us", "pc_1", "fastnet",
    # Terrestrial backbone (split into geographic rings)
    "terrestrial_eu_core_north",
    "terrestrial_eu_core_south",
    "terrestrial_na_core",
    "terrestrial_apac_core",
    "unknown",
]


@dataclass(frozen=True, slots=True)
class TopoDevice:
    hostname: str
    site_id: str
    role: Role
    vendor: VendorId
    vendor_controller: VendorController
    management_role: Literal["in_scope", "read_only"]
    mgmt_ip: str
    mgmt_ipv6: str
    loopback_ip: str
    loopback_ipv6: str
    # For BRANCH_CE: where the device physically sits and which POP it homes to.
    # For OBS-owned devices: both null (site_id is the POP).
    branch_location_country: str | None = None
    homes_to_pop: str | None = None


LinkRole = Literal[
    "data_plane",        # IGP / forwarding path — used by solver shortest-path
    "control_plane",     # iBGP / BGP-LS / peering — solver excludes from data forwarding
    "measurement",       # TWAMP / synthetic probes — out-of-band from forwarding
    "service_injection", # FW VNF insertion via redirect, not routing
    "management",        # OOB mgmt, no service traffic
]


@dataclass(frozen=True, slots=True)
class TopoLink:
    a: str
    b: str
    a_interface: str
    b_interface: str
    a_ip: str
    b_ip: str
    a_ipv6: str
    b_ipv6: str
    link_type: LinkType
    link_role: LinkRole
    capacity_gbps: float
    latency_ms: float
    jitter_ms: float
    isis_metric: int
    link_id: str = ""  # stable identifier for maintenance + audit refs
    carrier_id: CarrierId | None = None
    cable_system_id: CableSystemId | None = None
    cost_band: CostBand = "mid"
    transit_quality: TransitQuality = "standard"


@dataclass(frozen=True, slots=True)
class Topology:
    devices: tuple[TopoDevice, ...]
    links: tuple[TopoLink, ...]
    seed: int

    def by_hostname(self, hostname: str) -> TopoDevice:
        for d in self.devices:
            if d.hostname == hostname:
                return d
        raise KeyError(f"unknown device: {hostname!r}")

    def neighbours(self, hostname: str) -> tuple[str, ...]:
        result: list[str] = []
        for link in self.links:
            if link.a == hostname:
                result.append(link.b)
            elif link.b == hostname:
                result.append(link.a)
        return tuple(result)


__all__ = [
    "CableSystemId",
    "CarrierId",
    "CostBand",
    "LinkRole",
    "LinkType",
    "TopoDevice",
    "TopoLink",
    "Topology",
    "TransitQuality",
]
