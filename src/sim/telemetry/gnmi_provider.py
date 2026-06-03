"""OpenConfig gNMI value provider.

Per `docs_netgraph/01-vendor_specs.md` § gNMI / OpenConfig paths and
`03-transport_contracts.md` "Sim → Ingest: gNMI". The full gRPC server
(pygnmi adapter on `127.0.0.1:50051`) lands in Iter 3 alongside Ingest's
subscriber; Iter 1 ships the **data plane** — path → value resolution
against the runtime registry — plus a snapshot helper that materialises
what a `Subscribe ONCE` response would carry.

Supported path prefixes:
  /interfaces/interface[name=*]/state/{oper-status,admin-status,
                                       in-octets,out-octets,
                                       in-errors,out-errors,last-change}
  /network-instances/network-instance[name=*]/protocols/protocol[identifier=BGP]
    /bgp/neighbors/neighbor[neighbor-address=*]/state/session-state
  /system/cpu/state/avg
  /system/memory/state/used

Path syntax: gNMI string form. Wildcards allowed in `[name=*]`. The
resolver emits one update per matched element.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from src.sim.device_registry import Device, get_registry

# Map gNMI session-state names back from internal BGP state literal.
_BGP_STATE_TO_GNMI = {
    "Established": "ESTABLISHED", "Idle": "IDLE", "Active": "ACTIVE",
    "Connect": "CONNECT", "OpenSent": "OPENSENT",
    "OpenConfirm": "OPENCONFIRM",
}

_PATH_INTERFACE_RE = re.compile(
    r"^/interfaces/interface\[name=(?P<name>[^]]+)\]/state/(?P<leaf>[\w-]+)$"
)
_PATH_BGP_RE = re.compile(
    r"^/network-instances/network-instance\[name=(?P<ni>[^]]+)\]/"
    r"protocols/protocol\[identifier=BGP\]/bgp/"
    r"neighbors/neighbor\[neighbor-address=(?P<peer>[^]]+)\]/state/session-state$"
)
_PATH_CPU_RE = re.compile(r"^/system/cpu/state/avg$")
_PATH_MEM_RE = re.compile(r"^/system/memory/state/used$")


@dataclass(frozen=True, slots=True)
class GnmiUpdate:
    """One (path, value, timestamp) update — mirrors gNMI Update message."""

    device: str
    path: str
    value: Any
    ts_iso: str


def _iso_now() -> str:
    return datetime.now(tz=UTC).isoformat(
        timespec="milliseconds"
    ).replace("+00:00", "Z")


_COUNTER_LEAVES = {
    "in-octets": "if_in_bps",
    "out-octets": "if_out_bps",
    "in-errors": "if_in_errors",
    "out-errors": "if_out_errors",
}


def _interface_leaf(device: Device, name: str, leaf: str) -> Any:
    iface = device.interfaces.get(name)
    if iface is None:
        return None
    if leaf == "oper-status":
        return iface.oper_status
    if leaf == "admin-status":
        return iface.admin_status
    counter_key = _COUNTER_LEAVES.get(leaf)
    if counter_key is not None:
        return device.counters.get(counter_key, 0.0)
    if leaf == "last-change":
        return _iso_now()
    return None


def _bgp_leaf(device: Device, peer: str) -> Any:
    nbr = device.bgp_neighbors.get(peer)
    if nbr is None:
        return None
    return _BGP_STATE_TO_GNMI.get(nbr.state, "IDLE")


def resolve_one(device: Device, path: str) -> Any | None:
    """Resolve a single concrete (non-wildcard) gNMI path."""
    m = _PATH_INTERFACE_RE.match(path)
    if m:
        return _interface_leaf(device, m.group("name"), m.group("leaf"))
    m = _PATH_BGP_RE.match(path)
    if m:
        return _bgp_leaf(device, m.group("peer"))
    if _PATH_CPU_RE.match(path):
        return device.counters.get("cpu_pct", 0.0)
    if _PATH_MEM_RE.match(path):
        return device.counters.get("mem_pct", 0.0)
    return None


def walk_device(device: Device) -> Iterator[GnmiUpdate]:
    """Yield every supported leaf for one device."""
    ts = _iso_now()
    for iface_name in device.interfaces:
        for leaf in (
            "oper-status", "admin-status",
            "in-octets", "out-octets", "in-errors", "out-errors",
        ):
            path = f"/interfaces/interface[name={iface_name}]/state/{leaf}"
            value = _interface_leaf(device, iface_name, leaf)
            yield GnmiUpdate(device.hostname, path, value, ts)
    for peer_ip in device.bgp_neighbors:
        path = (
            f"/network-instances/network-instance[name=default]/protocols/"
            f"protocol[identifier=BGP]/bgp/neighbors/"
            f"neighbor[neighbor-address={peer_ip}]/state/session-state"
        )
        yield GnmiUpdate(
            device.hostname, path, _bgp_leaf(device, peer_ip), ts
        )
    yield GnmiUpdate(
        device.hostname, "/system/cpu/state/avg",
        device.counters.get("cpu_pct", 0.0), ts,
    )
    yield GnmiUpdate(
        device.hostname, "/system/memory/state/used",
        device.counters.get("mem_pct", 0.0), ts,
    )


def snapshot_all() -> list[GnmiUpdate]:
    """Materialise a Subscribe ONCE response across the whole fleet.

    Used by Ingest's gNMI subscriber stub (Iter 3) and by the soak harness.
    """
    out: list[GnmiUpdate] = []
    for device in get_registry().all():
        out.extend(walk_device(device))
    return out


def snapshot_device(hostname: str) -> list[GnmiUpdate]:
    device = get_registry().get(hostname)
    if device is None:
        return []
    return list(walk_device(device))


__all__ = [
    "GnmiUpdate",
    "resolve_one",
    "snapshot_all",
    "snapshot_device",
    "walk_device",
]
