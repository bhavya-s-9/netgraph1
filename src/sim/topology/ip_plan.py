"""IPv4 + IPv6 + BGP AS + ISIS metric allocator.

Per `docs_netgraph/01-topology_algorithms.md` IP allocator + BGP AS sections.

Address spaces:
- Loopback v4: 10.{region_octet}.{site_octet}.{device_octet}
- Loopback v6: 2001:db8:{site_hex}::{device_hex}
- Transit v4: /30 carved from 10.255.0.0/16
- Transit v6: /127 carved from 2001:db8:ffff::/64
- Customer-facing v4: /29 or /27 from 10.{200+region_octet}.0.0/16
- Management: 172.16.0.0/12 (out-of-band, not in topology graph)

Determinism: allocation order follows lex-sorted device hostnames and link
endpoint tuples. Same Topology → same address map.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field
from typing import Final

from src.sim.topology.cities import ALL_SITES, by_id
from src.sim.topology.models import TopoDevice, TopoLink

# Region → loopback octet range. 5G_core uses 192-255 per docs.
REGION_OCTET: Final[dict[str, int]] = {
    "EMEA": 0,
    "Americas": 64,
    "APAC": 128,
}
FIVEG_REGION_BASE: Final[int] = 192


@dataclass(frozen=True, slots=True)
class DeviceAddressing:
    """Loopback v4/v6 + management v4 for one device."""

    hostname: str
    loopback_v4: str
    loopback_v6: str
    mgmt_v4: str
    bgp_as: int


@dataclass(frozen=True, slots=True)
class LinkAddressing:
    """/30 v4 + /127 v6 endpoints for one transit link."""

    device_a: str
    device_b: str
    interface_a: str
    interface_b: str
    network_v4: str
    addr_a_v4: str
    addr_b_v4: str
    network_v6: str
    addr_a_v6: str
    addr_b_v6: str


@dataclass(frozen=True, slots=True)
class IpBgpPlan:
    """Full address + AS plan derived from a Topology."""

    device_addressing: tuple[DeviceAddressing, ...]
    link_addressing: tuple[LinkAddressing, ...]
    backbone_as: int
    by_hostname: dict[str, DeviceAddressing] = field(default_factory=dict)

    @classmethod
    def empty(cls) -> IpBgpPlan:
        return cls((), (), 65000, {})


BACKBONE_AS: Final[int] = 65000
CUSTOMER_AS_BASE: Final[int] = 65001
CUSTOMER_AS_CEILING: Final[int] = 65535


def _site_octet(site_id: str) -> int:
    for i, s in enumerate(ALL_SITES):
        if s.id == site_id:
            return i & 0xFF
    raise KeyError(f"unknown site: {site_id!r}")


def _device_region_octet(device: TopoDevice) -> int:
    if device.tier == "5g_core":
        return FIVEG_REGION_BASE
    return REGION_OCTET.get(device.region, 0)


def _loopback_v4(device: TopoDevice) -> str:
    site_octet = _site_octet(device.site_id)
    region_octet = _device_region_octet(device)
    octet4 = device.seq_in_site & 0xFF
    return f"10.{region_octet}.{site_octet}.{octet4}"


def _loopback_v6(device: TopoDevice) -> str:
    site_hex = format(_site_octet(device.site_id), "04x")
    dev_hex = format(device.seq_in_site, "04x")
    return f"2001:db8:{site_hex}::{dev_hex}"


def _mgmt_v4(device: TopoDevice) -> str:
    # 172.16.{site_octet}.{seq_in_site}; out-of-band.
    site_octet = _site_octet(device.site_id)
    return f"172.16.{site_octet}.{device.seq_in_site & 0xFF}"


def _customer_as_for(hostname: str) -> int:
    """Hash-stable customer AS mapping for non-backbone roles.

    Per `01-topology_algorithms.md`:  AS = 65001 + (hash(customer_id) % 535).
    Here we use the device hostname since customers attach in Iter 1.8.
    """
    import hashlib

    h = hashlib.blake2b(hostname.encode("utf-8"), digest_size=4).digest()
    n = int.from_bytes(h, "big", signed=False)
    span = CUSTOMER_AS_CEILING - CUSTOMER_AS_BASE + 1  # 535
    return CUSTOMER_AS_BASE + (n % span)


def _device_bgp_as(device: TopoDevice) -> int:
    """Backbone devices share `BACKBONE_AS`; customer-facing devices get a
    hash-stable private AS in 65001-65535.

    Backbone roles: P, RR (per `01-topology_algorithms.md`).
    Everything else (CE, PE customer-side, SDWAN, FW_VNF) → customer AS.
    5G NFs don't speak BGP; we still emit a backbone AS for completeness.
    """
    if device.role in ("P", "RR", "AMF", "SMF", "UPF", "NSSF", "AUSF",
                       "UDM", "UDR", "PCF", "NRF", "ROADM", "MGMT_SW",
                       "LEAF", "SPINE", "PE"):
        return BACKBONE_AS
    return _customer_as_for(device.hostname)


def allocate_devices(devices: tuple[TopoDevice, ...]) -> tuple[DeviceAddressing, ...]:
    """Build per-device loopback + mgmt + AS records."""
    out: list[DeviceAddressing] = []
    for d in sorted(devices, key=lambda x: x.hostname):
        out.append(
            DeviceAddressing(
                hostname=d.hostname,
                loopback_v4=_loopback_v4(d),
                loopback_v6=_loopback_v6(d),
                mgmt_v4=_mgmt_v4(d),
                bgp_as=_device_bgp_as(d),
            )
        )
    return tuple(out)


def allocate_links(
    links: tuple[TopoLink, ...]
) -> tuple[LinkAddressing, ...]:
    """Walk links in canonical order, assign /30 + /127 from transit pool."""
    v4_pool = ipaddress.IPv4Network("10.255.0.0/16")
    v6_pool = ipaddress.IPv6Network("2001:db8:ffff::/64")
    v4_iter = v4_pool.subnets(new_prefix=30)
    v6_iter = v6_pool.subnets(new_prefix=127)
    out: list[LinkAddressing] = []
    for link in sorted(
        links,
        key=lambda l: (l.device_a, l.device_b, l.link_type,
                       l.local_interface_a, l.local_interface_b),
    ):
        try:
            net4 = next(v4_iter)
            net6 = next(v6_iter)
        except StopIteration as e:
            raise RuntimeError("transit IP pool exhausted") from e
        hosts4 = list(net4.hosts())
        hosts6 = [net6.network_address, net6.network_address + 1]
        out.append(
            LinkAddressing(
                device_a=link.device_a,
                device_b=link.device_b,
                interface_a=link.local_interface_a,
                interface_b=link.local_interface_b,
                network_v4=str(net4),
                addr_a_v4=str(hosts4[0]),
                addr_b_v4=str(hosts4[1]),
                network_v6=str(net6),
                addr_a_v6=str(hosts6[0]),
                addr_b_v6=str(hosts6[1]),
            )
        )
    return tuple(out)


def build_plan(devices: tuple[TopoDevice, ...], links: tuple[TopoLink, ...]) -> IpBgpPlan:
    da = allocate_devices(devices)
    la = allocate_links(links)
    return IpBgpPlan(
        device_addressing=da,
        link_addressing=la,
        backbone_as=BACKBONE_AS,
        by_hostname={d.hostname: d for d in da},
    )


# Helper: how many subnets does the v4 transit pool hold?  /16 → /30 = 2^14.
TRANSIT_V4_CAPACITY: Final[int] = 16384

# Re-exports used by site octet lookup, exposed so tests can sanity-check.
_ = by_id


__all__ = [
    "BACKBONE_AS",
    "CUSTOMER_AS_BASE",
    "CUSTOMER_AS_CEILING",
    "DeviceAddressing",
    "FIVEG_REGION_BASE",
    "IpBgpPlan",
    "LinkAddressing",
    "REGION_OCTET",
    "TRANSIT_V4_CAPACITY",
    "allocate_devices",
    "allocate_links",
    "build_plan",
]
