"""Sim driver — v2 implementation that synthesises driver responses from the
topology manifest. Same interface as a v3 vendor driver; downstream code can't
tell which it's talking to.

Audit gap #11 — BGP neighbour realism. Real-world BGP runs between:
  - PE ↔ RR over iBGP overlay (not directly carried by data-plane links).
  - PE ↔ CE over eBGP customer edge (rare in our v2 model).
  - ASBR ↔ ASBR over eBGP transit peering.
  - LEAF ↔ SPINE in DC fabrics may run iBGP-in-VxLAN.
Plain P-P backbone interfaces do NOT carry BGP. We filter the neighbour list
by role-pair eligibility instead of "every data-plane link is a neighbour".

Audit gap #12 — IS-IS fault injection. Real ops need to test "what happens
when the IS-IS adjacency on interface X goes down." `protocol_fault_injector`
lets a test or scenario flip an adjacency to Down/Init while everything else
stays Up.

Audit gap #16 — manifest mtime check. Loader watches the manifest file's
mtime so a re-bootstrapped manifest is picked up without process restart.

Determinism: outputs are derived from the manifest snapshot and a
`nso_commit_id` keyed by topology_hash so snapshots are stable.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.napi.read.drivers.base import (
    BgpNeighbor,
    BgpTable,
    DeviceConfig,
    DriverError,
    InterfaceCounter,
    InterfaceCounters,
    IsisAdjacency,
    IsisState,
)

_MANIFEST = Path(__file__).resolve().parents[4] / "data" / "manifest" / "topology.json"


@dataclass
class _ManifestCache:
    path: Path = _MANIFEST
    data: dict[str, Any] | None = None
    mtime: float | None = None
    by_hostname: dict[str, dict[str, Any]] = field(default_factory=dict)
    links_by_hostname: dict[str, list[dict[str, Any]]] = field(default_factory=dict)

    def load(self) -> dict[str, Any]:
        if not self.path.exists():
            self.data = {
                "seed": 0,
                "devices": [],
                "links": [],
                "topology_hash": "uninitialised",
            }
            self.by_hostname = {}
            self.links_by_hostname = {}
            self.mtime = None
            return self.data
        mtime = self.path.stat().st_mtime
        if self.data is not None and self.mtime == mtime:
            return self.data
        # (Re)load + (re)index.
        self.data = json.loads(self.path.read_text(encoding="utf-8"))
        self.mtime = mtime
        self.by_hostname = {d["hostname"]: d for d in self.data["devices"]}
        self.links_by_hostname = {}
        for link in self.data["links"]:
            self.links_by_hostname.setdefault(link["a"], []).append(link)
            self.links_by_hostname.setdefault(link["b"], []).append(link)
        return self.data

    def reset(self) -> None:
        self.data = None
        self.mtime = None
        self.by_hostname.clear()
        self.links_by_hostname.clear()


_CACHE = _ManifestCache()


def _load_topology() -> dict[str, Any]:
    return _CACHE.load()


def _index_by_hostname() -> dict[str, dict[str, Any]]:
    _CACHE.load()
    return _CACHE.by_hostname


def _links_by_hostname() -> dict[str, list[dict[str, Any]]]:
    _CACHE.load()
    return _CACHE.links_by_hostname


def _device_or_raise(hostname: str, query: str) -> dict[str, Any]:
    idx = _index_by_hostname()
    device = idx.get(hostname)
    if device is None:
        raise DriverError(hostname=hostname, query=query, reason="device not found in manifest")  # type: ignore[arg-type]
    return device


def _nso_commit_id() -> str:
    topo_hash = _load_topology().get("topology_hash", "")
    return f"sim-{topo_hash[:12]}" if topo_hash else "sim-uninitialised"


def _stable_int(seed: str, lo: int, hi: int) -> int:
    h = hashlib.sha256(seed.encode("utf-8")).digest()
    raw = int.from_bytes(h[:4], "big")
    span = hi - lo + 1
    return lo + (raw % span)


# Role-pair → (BGP carried, address family) — audit gap #11.
# True means: a peering session exists between these two roles. Address family
# is the dominant one for that pair.
_BGP_ELIGIBLE: dict[tuple[str, str], tuple[bool, str]] = {
    # iBGP overlay between PE and RR (route reflector).
    ("PE_VPN", "RR"): (True, "vpnv4"),
    ("PE_INTERNET", "RR"): (True, "ipv4_unicast"),
    # eBGP customer edge — modelled directly between BRANCH_CE and PE_VPN.
    ("BRANCH_CE", "PE_VPN"): (True, "ipv4_unicast"),
    # eBGP transit between ASBRs.
    ("ASBR", "ASBR"): (True, "ipv4_unicast"),
    # Datacentre fabric — LEAF↔SPINE iBGP-in-VxLAN.
    ("LEAF", "SPINE"): (True, "ipv4_unicast"),
}


def _bgp_for_pair(role_a: str, role_b: str) -> tuple[bool, str]:
    if (role_a, role_b) in _BGP_ELIGIBLE:
        return _BGP_ELIGIBLE[(role_a, role_b)]
    if (role_b, role_a) in _BGP_ELIGIBLE:
        return _BGP_ELIGIBLE[(role_b, role_a)]
    return (False, "")


def _render_config(device: dict[str, Any]) -> str:
    """Tiny vendor-flavoured config stub. Real configs would be 10k+ lines."""
    hostname = device["hostname"]
    vendor = device["vendor"]
    loopback = device["loopback_ip"]
    mgmt = device["mgmt_ip"]
    if "cisco" in vendor:
        body = f"""hostname {hostname}
!
interface Loopback0
 ip address {loopback} 255.255.255.255
!
interface MgmtEth0/RP0/CPU0/0
 ip address {mgmt} 255.255.255.0
!
router isis CORE
 net 49.0001.{hostname.replace('-', '.')}.00
!
"""
    elif "juniper" in vendor:
        body = f"""system {{
    host-name {hostname};
}}
interfaces {{
    lo0 {{
        unit 0 {{
            family inet {{
                address {loopback}/32;
            }}
        }}
    }}
}}
protocols {{
    isis {{
        level 2 wide-metrics-only;
    }}
}}
"""
    elif "nokia" in vendor:
        body = f"""system {{
    name "{hostname}"
}}
router {{
    interface "system" {{
        ipv4 {{ primary {{ address {loopback} prefix-length 32 }} }}
    }}
}}
"""
    else:
        body = f"hostname {hostname}\n"
    return body


@dataclass
class ProtocolFaultInjector:
    """Audit gap #12 — flip routing-protocol state per (hostname, interface).

    Used by scenario tests + Mitigation-Agent training so IS-IS doesn't always
    return `Up`.
    """

    _isis_down: set[tuple[str, str]] = field(default_factory=set)
    _bgp_down: set[tuple[str, str]] = field(default_factory=set)

    def isis_down(self, hostname: str, interface: str) -> None:
        self._isis_down.add((hostname, interface))

    def bgp_down(self, hostname: str, neighbor_ip: str) -> None:
        self._bgp_down.add((hostname, neighbor_ip))

    def isis_heal(self, hostname: str, interface: str) -> None:
        self._isis_down.discard((hostname, interface))

    def bgp_heal(self, hostname: str, neighbor_ip: str) -> None:
        self._bgp_down.discard((hostname, neighbor_ip))

    def reset(self) -> None:
        self._isis_down.clear()
        self._bgp_down.clear()

    def is_isis_down(self, hostname: str, interface: str) -> bool:
        return (hostname, interface) in self._isis_down

    def is_bgp_down(self, hostname: str, neighbor_ip: str) -> bool:
        return (hostname, neighbor_ip) in self._bgp_down


_PROTO_FAULTS = ProtocolFaultInjector()


def protocol_fault_injector() -> ProtocolFaultInjector:
    return _PROTO_FAULTS


async def _maybe_async() -> None:
    """A no-op `await` so sim methods are real coroutines (matches v3 timing)."""
    await asyncio.sleep(0)


class SimDriver:
    """In-process driver — answers from the topology manifest."""

    vendor: str = "sim"

    async def get_config(self, hostname: str) -> DeviceConfig:
        await _maybe_async()
        device = _device_or_raise(hostname, "config")
        text = _render_config(device)
        return DeviceConfig(
            hostname=hostname,
            vendor=device["vendor"],
            config_text=text,
            captured_at=datetime.now(UTC),
            nso_commit_id=_nso_commit_id() if device["vendor_controller"] == "nso" else None,
            config_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        )

    async def get_bgp_table(self, hostname: str) -> BgpTable:
        await _maybe_async()
        local = _device_or_raise(hostname, "bgp_table")
        local_role = local["role"]
        links = _links_by_hostname().get(hostname, [])
        neighbours: list[BgpNeighbor] = []
        seen: set[str] = set()
        for link in links:
            other = link["b"] if link["a"] == hostname else link["a"]
            if other in seen:
                continue
            seen.add(other)
            peer_device = _index_by_hostname().get(other)
            if peer_device is None:
                continue
            eligible, afi = _bgp_for_pair(local_role, peer_device["role"])
            if not eligible:
                continue
            other_ip = link["b_ip"] if link["a"] == hostname else link["a_ip"]
            if _PROTO_FAULTS.is_bgp_down(hostname, other_ip):
                state: BgpNeighbor.__annotations__[state] = "Idle"  # type: ignore[name-defined]
                uptime = 0
                prefixes = 0
            else:
                state = "Established"
                uptime = _stable_int(f"bgp:{hostname}:{other}", 60, 86400 * 30)
                prefixes = _stable_int(f"bgp:{hostname}:{other}:pfx", 100, 850_000)
            neighbours.append(
                BgpNeighbor(
                    neighbor_ip=other_ip,
                    remote_as=5511,  # OBS AS
                    state=state,
                    uptime_seconds=uptime,
                    prefixes_received=prefixes,
                    address_family=afi,  # type: ignore[arg-type]
                )
            )
        return BgpTable(
            hostname=hostname,
            neighbors=tuple(neighbours),
            captured_at=datetime.now(UTC),
        )

    async def get_isis_state(self, hostname: str) -> IsisState:
        await _maybe_async()
        device = _device_or_raise(hostname, "isis_state")
        links = _links_by_hostname().get(hostname, [])
        adjacencies: list[IsisAdjacency] = []
        for link in links:
            if link.get("link_role") != "data_plane":
                continue
            other = link["b"] if link["a"] == hostname else link["a"]
            iface = link["a_interface"] if link["a"] == hostname else link["b_interface"]
            holdtime = _stable_int(f"isis:{hostname}:{other}", 9, 27)
            state: IsisAdjacency.__annotations__[state] = (  # type: ignore[name-defined]
                "Down" if _PROTO_FAULTS.is_isis_down(hostname, iface) else "Up"
            )
            adjacencies.append(
                IsisAdjacency(
                    neighbor_id=other,
                    interface=iface,
                    state=state,
                    level="L2",
                    holdtime_seconds=holdtime,
                )
            )
        return IsisState(
            hostname=hostname,
            area_id=f"49.{device['site_id'].zfill(4)}",
            adjacencies=tuple(adjacencies),
            captured_at=datetime.now(UTC),
        )

    async def get_interface_counters(self, hostname: str) -> InterfaceCounters:
        await _maybe_async()
        _device_or_raise(hostname, "interface_counters")
        links = _links_by_hostname().get(hostname, [])
        counters: list[InterfaceCounter] = []
        now = datetime.now(UTC)
        for link in links:
            iface = link["a_interface"] if link["a"] == hostname else link["b_interface"]
            in_oct = _stable_int(f"ctr:{hostname}:{iface}:in", 10**9, 10**13)
            out_oct = _stable_int(f"ctr:{hostname}:{iface}:out", 10**9, 10**13)
            errors = _stable_int(f"ctr:{hostname}:{iface}:err", 0, 50)
            counters.append(
                InterfaceCounter(
                    interface=iface,
                    in_octets=in_oct,
                    out_octets=out_oct,
                    in_errors=errors,
                    out_errors=errors,
                    in_discards=errors // 5,
                    out_discards=errors // 5,
                    operational_state="up",
                    captured_at=now,
                )
            )
        return InterfaceCounters(
            hostname=hostname,
            interfaces=tuple(counters),
            captured_at=now,
        )

    async def stream_interface_counters(
        self,
        hostname: str,
        *,
        interval_seconds: float = 5.0,
    ) -> AsyncIterator[InterfaceCounters]:
        """gNMI-style streaming substitute — periodic snapshots."""
        while True:
            yield await self.get_interface_counters(hostname)
            await asyncio.sleep(interval_seconds)


def reset_caches() -> None:
    """Clear loaded manifest caches — useful when the manifest is regenerated."""
    _CACHE.reset()
