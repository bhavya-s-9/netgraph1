"""Driver interface + canonical query result types.

Every vendor driver implements the same five operations, returning the same
result shapes. Downstream callers (the cache, the snapshot service, agents)
never see vendor-specific output. v3 swap-in for a vendor is a single-file
replacement.

The async generator method `stream_interface_counters` is the gNMI
dial-out / gRPC streaming path; v2 sim driver emulates with a poll loop, v3
drivers wire gnmi client subscriptions.

Operational prerequisite (not a coding task): real drivers reach devices via
mgmt-VRF + firewall ACL allowing the NAPI-Read host's source IP. Document
when wiring v3.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol, runtime_checkable

QueryType = Literal[
    "config",
    "bgp_table",
    "isis_state",
    "interface_counters",
    "show_interfaces",
]


@dataclass(frozen=True, slots=True)
class DeviceConfig:
    hostname: str
    vendor: str
    config_text: str
    captured_at: datetime
    nso_commit_id: str | None = None  # populated when device is in NSO-managed fleet
    config_hash: str = ""


@dataclass(frozen=True, slots=True)
class BgpNeighbor:
    neighbor_ip: str
    remote_as: int
    state: Literal["Established", "Idle", "Active", "OpenSent", "OpenConfirm"]
    uptime_seconds: int
    prefixes_received: int
    address_family: Literal["ipv4_unicast", "ipv6_unicast", "vpnv4", "vpnv6"]


@dataclass(frozen=True, slots=True)
class BgpTable:
    hostname: str
    neighbors: tuple[BgpNeighbor, ...]
    captured_at: datetime


@dataclass(frozen=True, slots=True)
class IsisAdjacency:
    neighbor_id: str
    interface: str
    state: Literal["Up", "Init", "Down"]
    level: Literal["L1", "L2", "L1L2"]
    holdtime_seconds: int


@dataclass(frozen=True, slots=True)
class IsisState:
    hostname: str
    area_id: str
    adjacencies: tuple[IsisAdjacency, ...]
    captured_at: datetime


@dataclass(frozen=True, slots=True)
class InterfaceCounter:
    interface: str
    in_octets: int
    out_octets: int
    in_errors: int
    out_errors: int
    in_discards: int
    out_discards: int
    operational_state: Literal["up", "down", "admin-down"]
    captured_at: datetime


@dataclass(frozen=True, slots=True)
class InterfaceCounters:
    hostname: str
    interfaces: tuple[InterfaceCounter, ...]
    captured_at: datetime


@dataclass(frozen=True, slots=True)
class DriverError(Exception):
    hostname: str
    query: QueryType
    reason: str

    def __str__(self) -> str:
        return f"driver error [{self.hostname} / {self.query}]: {self.reason}"


@runtime_checkable
class Driver(Protocol):
    """A vendor driver. v3 implementations vary; v2 uses SimDriver."""

    vendor: str

    async def get_config(self, hostname: str) -> DeviceConfig: ...
    async def get_bgp_table(self, hostname: str) -> BgpTable: ...
    async def get_isis_state(self, hostname: str) -> IsisState: ...
    async def get_interface_counters(self, hostname: str) -> InterfaceCounters: ...
    async def stream_interface_counters(
        self,
        hostname: str,
        *,
        interval_seconds: float = 5.0,
    ) -> AsyncIterator[InterfaceCounters]: ...


# Per-query-type latency budgets (Round-5 criterion: per-query, not single bound).
#   show_interfaces: sub-second           — cheap snapshot
#   interface_counters: 1-2s              — SNMP walk
#   bgp_table: 5-30s                      — full table dump can be megabytes
#   isis_state: 1-5s                      — depends on area size
#   config: 2-10s                         — RESTCONF or NETCONF get-config
LATENCY_BUDGETS_MS: dict[QueryType, int] = {
    "show_interfaces": 500,
    "interface_counters": 2_000,
    "bgp_table": 30_000,
    "isis_state": 5_000,
    "config": 10_000,
}


@dataclass(frozen=True, slots=True)
class LatencyBudget:
    query: QueryType
    budget_ms: int
    actual_ms: int

    @property
    def within_budget(self) -> bool:
        return self.actual_ms <= self.budget_ms


@dataclass
class DriverRegistry:
    """Vendor -> driver mapping. Used by NAPI-Read main to dispatch by device."""

    _drivers: dict[str, Driver] = field(default_factory=dict)
    _fallback: Driver | None = None

    def register(self, vendor: str, driver: Driver) -> None:
        self._drivers[vendor] = driver

    def set_fallback(self, driver: Driver) -> None:
        self._fallback = driver

    def get(self, vendor: str) -> Driver:
        if vendor in self._drivers:
            return self._drivers[vendor]
        if self._fallback is not None:
            return self._fallback
        raise KeyError(f"no driver for vendor {vendor!r} and no fallback")

    def known_vendors(self) -> tuple[str, ...]:
        return tuple(self._drivers.keys())
