"""Runtime device state registry.

Per `docs_netgraph/01-simulation_logic.md` "State model". The topology
builder produces immutable `TopoDevice` records; the registry hydrates each
into a mutable `Device` carrying oper-state, neighbour tables, counters, and
the name-mangled active fault.

Memory footprint estimate (per `01-simulation_logic.md`): ~5 KB / device →
~10 MB for 2000 devices. Within budget.

Zero-cheat invariant: `__active_fault` is name-mangled. No northbound API
returns it; tests in Iter 2 enforce this.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from threading import RLock
from typing import Literal

from src.sim.topology.ip_plan import DeviceAddressing
from src.sim.topology.models import TopoDevice, TopoLink
from src.sim.topology.roles import Role, VendorId

OperStatus = Literal["UP", "DOWN", "DEGRADED"]
AdminStatus = Literal["UP", "DOWN"]
BgpState = Literal["Established", "Active", "Idle", "OpenSent", "OpenConfirm", "Connect"]
OspfState = Literal["Full", "Init", "2-Way", "ExStart", "Exchange", "Loading", "Down"]
IsisState = Literal["Up", "Init", "Down"]


@dataclass(slots=True)
class InterfaceState:
    """Runtime state of one physical/virtual interface."""

    name: str
    bandwidth_gbps: float
    admin_status: AdminStatus = "UP"
    oper_status: OperStatus = "UP"
    ipv4: str | None = None
    ipv6: str | None = None
    isis_metric: int = 100
    ospf_cost: int = 100
    peer_device: str | None = None
    peer_interface: str | None = None
    link_type: str | None = None
    description: str = ""


@dataclass(slots=True)
class BgpNeighbor:
    peer_ip: str
    peer_device: str
    peer_as: int
    local_as: int
    state: BgpState = "Established"
    address_family: str = "ipv4 unicast"
    prefix_in: int = 0
    prefix_out: int = 0


@dataclass(slots=True)
class OspfNeighbor:
    neighbor_id: str
    peer_device: str
    interface: str
    state: OspfState = "Full"


@dataclass(slots=True)
class IsisNeighbor:
    system_id: str
    peer_device: str
    interface: str
    state: IsisState = "Up"
    level: Literal[1, 2] = 2


@dataclass(slots=True)
class _ActiveFault:
    """Sim-internal record of which fault is active on the device.

    Stored in the private `__active_fault` attribute so it's not part of any
    public field. Iter 2 wires the actual fault state into this record.
    """

    fault_id: str
    injected_at_iso: str
    target_interface: str | None
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(slots=True)
class Device:
    """Runtime device state. Mutable — kept in the registry's memory."""

    hostname: str
    site_id: str
    region: str
    vendor: VendorId
    role: Role
    os_version: str
    tier: str
    seq_in_site: int

    # Address plan
    loopback_v4: str
    loopback_v6: str
    mgmt_v4: str
    bgp_as: int

    # Operational state
    admin_status: AdminStatus = "UP"
    oper_status: OperStatus = "UP"

    # Interfaces keyed by interface name.
    interfaces: dict[str, InterfaceState] = field(default_factory=dict)

    # Adjacency tables keyed by (peer_ip / system_id / neighbor_id).
    bgp_neighbors: dict[str, BgpNeighbor] = field(default_factory=dict)
    ospf_neighbors: dict[str, OspfNeighbor] = field(default_factory=dict)
    isis_neighbors: dict[str, IsisNeighbor] = field(default_factory=dict)

    # Counters keyed by metric name; values are last-emitted readings.
    counters: dict[str, float] = field(default_factory=dict)

    # Running config snapshot. Populated by Iter 5 (NAPI).
    running_config: dict[str, object] = field(default_factory=dict)

    # Name-mangled private fault state. Zero-cheat invariant.
    # Iter 9 (2026-06-01) — multi-fault model: a device can carry several
    # active faults simultaneously (fiber cut + BGP flap + buffer drop
    # all at once). The list is the source of truth; engine `_active` is
    # keyed by `(hostname, fault_id)` to mirror it.
    _Device__active_fault: list[_ActiveFault] = field(default_factory=list, repr=False)

    @property
    def is_faulty_internal(self) -> bool:
        """Sim-internal probe. Never exposed via northbound API."""
        return bool(self._Device__active_fault)

    def public_view(self) -> dict[str, object]:
        """Northbound-safe dict — no fault info, no internal state.

        SR / FlexAlgo state added 2026-06-01 (Iter 5 deep-gap B) so the
        NAPI snapshot path can capture operator-applied SR policies +
        FlexAlgo plane membership for rollback. These are NAPI-applied
        config, not fault truth — exposing them does NOT cross the
        zero-cheat boundary in ADR-0019."""
        rc = self.running_config
        sr_policies = rc.get("sr_policies") if isinstance(rc, dict) else None
        flex_algo = rc.get("flex_algo") if isinstance(rc, dict) else None
        return {
            "hostname": self.hostname,
            "site": self.site_id,
            "region": self.region,
            "vendor": self.vendor,
            "role": self.role,
            "os_version": self.os_version,
            "tier": self.tier,
            "admin_status": self.admin_status,
            "oper_status": self.oper_status,
            "management_ip": self.mgmt_v4,
            "loopback_ip": self.loopback_v4,
            "loopback_ipv6": self.loopback_v6,
            "bgp_as": self.bgp_as,
            "interface_count": len(self.interfaces),
            # Operator-applied state (sim-as-grader populated via NAPI).
            "sr_policies": sr_policies if isinstance(sr_policies, dict) else {},
            "flex_algo": flex_algo if isinstance(flex_algo, dict) else {},
        }


class DeviceRegistry:
    """Process-singleton runtime device store.

    Thread-safe via an `RLock` so the scenario engine + telemetry emitter +
    sim endpoints can mutate concurrently without races.

    Bootstrap path: `DeviceRegistry.bootstrap(topology, plan)` builds every
    device + interface + neighbour from a frozen Topology + IpBgpPlan.
    """

    def __init__(self) -> None:
        self._devices: dict[str, Device] = {}
        self._lock = RLock()
        self._bootstrapped = False

    def bootstrap(
        self,
        devices: Iterable[TopoDevice],
        links: Iterable[TopoLink],
        addressing: Iterable[DeviceAddressing],
    ) -> None:
        """One-shot loader. Idempotent; second call wipes prior state."""
        with self._lock:
            self._devices.clear()
            addr_by_host = {a.hostname: a for a in addressing}
            for td in devices:
                addr = addr_by_host[td.hostname]
                self._devices[td.hostname] = Device(
                    hostname=td.hostname,
                    site_id=td.site_id,
                    region=td.region,
                    vendor=td.vendor,
                    role=td.role,
                    os_version=td.os_version,
                    tier=td.tier,
                    seq_in_site=td.seq_in_site,
                    loopback_v4=addr.loopback_v4,
                    loopback_v6=addr.loopback_v6,
                    mgmt_v4=addr.mgmt_v4,
                    bgp_as=addr.bgp_as,
                )
            self._wire_interfaces(links)
            self._bootstrapped = True

    def _wire_interfaces(self, links: Iterable[TopoLink]) -> None:
        for link in links:
            a = self._devices.get(link.device_a)
            b = self._devices.get(link.device_b)
            if a is None or b is None:
                continue
            a.interfaces[link.local_interface_a] = InterfaceState(
                name=link.local_interface_a,
                bandwidth_gbps=link.bandwidth_gbps,
                isis_metric=link.isis_metric,
                ospf_cost=link.ospf_cost,
                peer_device=b.hostname,
                peer_interface=link.local_interface_b,
                link_type=link.link_type,
            )
            b.interfaces[link.local_interface_b] = InterfaceState(
                name=link.local_interface_b,
                bandwidth_gbps=link.bandwidth_gbps,
                isis_metric=link.isis_metric,
                ospf_cost=link.ospf_cost,
                peer_device=a.hostname,
                peer_interface=link.local_interface_a,
                link_type=link.link_type,
            )

    def get(self, hostname: str) -> Device | None:
        with self._lock:
            return self._devices.get(hostname)

    def require(self, hostname: str) -> Device:
        d = self.get(hostname)
        if d is None:
            raise KeyError(f"unknown device: {hostname!r}")
        return d

    def all(self) -> list[Device]:
        with self._lock:
            return list(self._devices.values())

    def by_role(self, role: Role) -> list[Device]:
        with self._lock:
            return [d for d in self._devices.values() if d.role == role]

    def by_site(self, site_id: str) -> list[Device]:
        with self._lock:
            return [d for d in self._devices.values() if d.site_id == site_id]

    def __len__(self) -> int:
        return len(self._devices)

    def __iter__(self) -> Iterator[Device]:
        return iter(self.all())

    @property
    def bootstrapped(self) -> bool:
        return self._bootstrapped


# Process-singleton accessor.
_registry: DeviceRegistry | None = None


def get_registry() -> DeviceRegistry:
    global _registry
    if _registry is None:
        _registry = DeviceRegistry()
    return _registry


def reset_registry() -> None:
    """Drop the singleton — used by tests and `POST /sim/reset`."""
    global _registry
    _registry = None


__all__ = [
    "AdminStatus",
    "BgpNeighbor",
    "BgpState",
    "Device",
    "DeviceRegistry",
    "InterfaceState",
    "IsisNeighbor",
    "IsisState",
    "OperStatus",
    "OspfNeighbor",
    "OspfState",
    "get_registry",
    "reset_registry",
]
