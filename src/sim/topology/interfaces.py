"""Per-vendor interface naming.

Real vendors use different syntaxes (Cisco `GigabitEthernet0/0/1`,
Nokia `1/1/c1`, Juniper `ge-0/0/1`, Huawei `GigabitEthernet0/0/1`,
Ericsson NF uses logical port `port-1`). The grader grammars in
`docs_netgraph/01-vendor_grammars_full.md` parse the same syntax we emit
here, so realism is end-to-end.

Iteration 1 needs interface names good enough for topology + telemetry; full
grammar conformance for NAPI renders lands in Iter 5.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.sim.topology.roles import VendorId


@dataclass(slots=True)
class InterfaceAllocator:
    """Allocates monotonically-numbered interface names per device.

    Per-vendor format follows real CLI syntax so vendor parsers stay
    realistic. Bandwidth class picks the family (Gig vs TenGig vs HundredGig).
    """

    vendor: VendorId
    # Per-device counters keyed by physical class.
    _counters: dict[tuple[str, str], int] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self._counters is None:
            self._counters = {}

    def allocate(self, hostname: str, bandwidth_gbps: float) -> str:
        """Return the next interface name on `hostname` at the given bandwidth.

        Bandwidth class → interface family:
            ≥ 100 Gbps → "100G"
            ≥ 40 Gbps  → "40G"
            ≥ 10 Gbps  → "10G"
            else       → "1G"

        For vendors whose interface format encodes the family (Cisco, Nokia,
        Juniper, Huawei), counters are scoped per (hostname, family) — that
        matches how real chassis enumerate ports per media type. For Ericsson
        (port-N is family-agnostic), the counter is scoped per hostname only
        so names don't collide across families.
        """
        cls = self._bw_class(bandwidth_gbps)
        key: tuple[str, str] = (
            (hostname, "*") if self.vendor == "ericsson" else (hostname, cls)
        )
        n = self._counters.get(key, 0) + 1
        self._counters[key] = n
        return self._format(cls, n)

    @staticmethod
    def _bw_class(gbps: float) -> str:
        if gbps >= 100:
            return "100G"
        if gbps >= 40:
            return "40G"
        if gbps >= 10:
            return "10G"
        return "1G"

    def _format(self, cls: str, n: int) -> str:
        # Vendor-specific real-CLI shapes. Slot/port pair = (0, n) for sim
        # simplicity; chassis multi-slot modelled later if Iter 4 needs it.
        if self.vendor == "cisco_iosxe":
            return {
                "1G": f"GigabitEthernet0/0/{n}",
                "10G": f"TenGigabitEthernet0/0/{n}",
                "40G": f"FortyGigabitEthernet0/0/{n}",
                "100G": f"HundredGigE0/0/{n}",
            }[cls]
        if self.vendor == "cisco_iosxr":
            return {
                "1G": f"GigabitEthernet0/0/0/{n}",
                "10G": f"TenGigE0/0/0/{n}",
                "40G": f"FortyGigE0/0/0/{n}",
                "100G": f"HundredGigE0/0/0/{n}",
            }[cls]
        if self.vendor == "nokia_sros":
            # Nokia uses slot/mda/port; sub-port for 100G+ uses cN notation.
            if cls in ("100G", "40G"):
                return f"1/1/c{n}"
            return f"1/1/{n}"
        if self.vendor == "juniper_junos":
            return {
                "1G": f"ge-0/0/{n}",
                "10G": f"xe-0/0/{n}",
                "40G": f"et-0/0/{n}",
                "100G": f"et-0/0/{n}",
            }[cls]
        if self.vendor == "huawei_vrp":
            return {
                "1G": f"GigabitEthernet0/0/{n}",
                "10G": f"10GE0/0/{n}",
                "40G": f"40GE0/0/{n}",
                "100G": f"100GE0/0/{n}",
            }[cls]
        if self.vendor == "ericsson":
            return f"port-{n}"
        raise ValueError(f"unknown vendor: {self.vendor!r}")


__all__ = ["InterfaceAllocator"]
