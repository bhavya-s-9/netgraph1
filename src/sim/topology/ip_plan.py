"""IPv4 + IPv6 dual-stack IP address plan.

v2 critique fix: previously RFC 1918 only. Real OBS services are dual-stack.

IPv4 plan:
- Loopback:        10.0.0.0/16    (one /32 per device)
- Management:      10.1.0.0/16    (per-site /24)
- P2P backbone:    10.10.0.0/14   (per-link /31)

IPv6 plan:
- Loopback:        2001:db8:0::/48    (one /128 per device)
- Management:      2001:db8:1::/48
- P2P backbone:    2001:db8:f000::/40 (per-link /127)
"""

from __future__ import annotations

from dataclasses import dataclass

# IPv4
LOOPBACK_PREFIX_V4 = "10.0"
MGMT_PREFIX_V4 = "10.1"
P2P_PREFIXES_V4 = ("10.10", "10.11", "10.12", "10.13")

# IPv6 (documentation prefix 2001:db8::/32 per RFC 3849)
LOOPBACK_PREFIX_V6 = "2001:db8:0"
MGMT_PREFIX_V6 = "2001:db8:1"
P2P_PREFIX_V6 = "2001:db8:f000"


@dataclass(frozen=True, slots=True)
class IpAllocator:
    """Deterministic IP allocator keyed by indices (no global state)."""

    def loopback(self, device_index: int) -> str:
        a = (device_index >> 8) & 0xFF
        b = device_index & 0xFF
        return f"{LOOPBACK_PREFIX_V4}.{a}.{b}"

    def loopback_v6(self, device_index: int) -> str:
        return f"{LOOPBACK_PREFIX_V6}::{device_index:x}"

    def mgmt(self, site_index: int, device_index_within_site: int) -> str:
        return f"{MGMT_PREFIX_V4}.{site_index & 0xFF}.{device_index_within_site & 0xFF}"

    def mgmt_v6(self, site_index: int, device_index_within_site: int) -> str:
        return f"{MGMT_PREFIX_V6}:{site_index:x}::{device_index_within_site:x}"

    def p2p_pair(self, link_index: int) -> tuple[str, str]:
        absolute = link_index * 2
        prefix = P2P_PREFIXES_V4[(absolute >> 24) % len(P2P_PREFIXES_V4)]
        a = (absolute >> 16) & 0xFF
        b = (absolute >> 8) & 0xFF
        c0 = absolute & 0xFE
        c1 = c0 | 0x01
        return f"{prefix}.{a}.{b}.{c0}", f"{prefix}.{a}.{b}.{c1}"

    def p2p_pair_v6(self, link_index: int) -> tuple[str, str]:
        """Return a /127 pair for a backbone link."""
        # Use link_index as the suffix; even = first host, odd = second.
        a = (link_index * 2) & 0xFFFF
        b = a | 0x0001
        return f"{P2P_PREFIX_V6}::{a:x}", f"{P2P_PREFIX_V6}::{b:x}"


__all__ = [
    "IpAllocator",
    "LOOPBACK_PREFIX_V4",
    "LOOPBACK_PREFIX_V6",
    "MGMT_PREFIX_V4",
    "MGMT_PREFIX_V6",
    "P2P_PREFIXES_V4",
    "P2P_PREFIX_V6",
]
