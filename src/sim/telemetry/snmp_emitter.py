"""Vendor-aware SNMP trap emitter.

Per `docs_netgraph/03-transport_contracts.md` "Sim → Ingest: SNMP traps".
Sim emits trap PDUs via pysnmp to UDP 162 on loopback; a forwarder converts
to HTTP POST for Ingest. Iter 1 carries the structured record + optional
UDP send (binary placeholder); Iter 3 wires pysnmp-real PDU encoding +
the forwarder.

OID lookup priority:
1. Catalogue `Fault.snmp_oids` entry matching device's vendor (carries
   per-vendor varbinds).
2. Canonical `VendorModel.snmp_oids` map by alarm-type.
3. Skip emission and return None.
"""

from __future__ import annotations

import asyncio
import collections
import os
import socket
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from src.sim.device_registry import get_registry
from src.sim.scenarios.loader import fault as fault_by_id
from src.sim.vendors import get_vendor_model

RING_CAPACITY = 4096
TRAP_HOST = os.environ.get("SIM_SNMP_UDP_HOST", "127.0.0.1")
TRAP_PORT = int(os.environ.get("SIM_SNMP_UDP_PORT", "5162"))
UDP_ENABLED = os.environ.get("SIM_SNMP_UDP_ENABLED", "0") == "1"


# Alarm-type → canonical OID-map key. Falls back to alarm_type itself.
_ALARM_TO_OID_KEY: dict[str, str] = {
    "interface_down":               "interface_down",
    "interface_up":                 "interface_up",
    "bgp_lost":                     "bgp_backward_transition",
    "bgp_session_drop":             "bgp_backward_transition",
    "bgp_established":              "bgp_established",
    "ospf_dead":                    "ospf_nbr_state_change",
    "ospf_adjacency_loss":          "ospf_nbr_state_change",
    "ospf_adjacency_up":            "ospf_nbr_state_change",
    "isis_dead":                    "isis_adjacency_change",
    "isis_adjacency_loss":          "isis_adjacency_change",
    "linecard_crash":               "linecard_status_change",
    "power_supply_fail":            "power_supply_change",
    "thermal_alarm":                "thermal_status_change",
    "fan_failure":                  "fan_status_change",
    "lsp_down":                     "mpls_te_tunnel_down",
    "ldp_session_drop":             "mpls_ldp_session_down",
    "transceiver_low_power":        "optical_low_power",
    "memory_exhaustion":            "memory_pool_low",
    "unauthorized_config_change":   "config_change",
}


@dataclass(slots=True)
class TrapRecord:
    """One SNMP trap PDU in structured form (matches forwarder payload)."""

    ts_iso: str
    source_hostname: str
    vendor: str
    fault_id: str
    alarm_type: str
    target_interface: str | None
    trap_oid: str
    varbinds: dict[str, Any] = field(default_factory=dict)


def _resolve_oid(vendor: str, alarm_type: str, fault_id: str) -> tuple[
    str | None, dict[str, Any]
]:
    """Catalogue first (per-fault), vendor canonical map second."""
    spec = fault_by_id(fault_id)
    for entry in spec.snmp_oids:
        if entry.vendor == vendor:
            return entry.oid, dict(entry.varbinds)
    model = get_vendor_model(vendor)  # type: ignore[arg-type]
    key = _ALARM_TO_OID_KEY.get(alarm_type, alarm_type)
    oid = model.snmp_oids.get(key)
    return oid, {}


def _substitute_varbinds(
    varbinds: dict[str, Any], *, interface: str | None, ifindex: int
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in varbinds.items():
        if isinstance(v, str):
            if v == "<INTERFACE>":
                out[k] = interface or ""
            elif v == "<INTERFACE_IFINDEX>":
                if ifindex != 0:
                    out[k] = ifindex
                # ifindex=0 means interface unknown — omit so ingest
                # doesn't misread it as a system-level (ifIndex=0) trap.
            else:
                out[k] = v
        else:
            out[k] = v
    return out


def _ifindex_for(hostname: str, interface: str | None) -> int:
    dev = get_registry().get(hostname)
    if dev is None or interface is None:
        return 0
    for idx, name in enumerate(dev.interfaces, start=1):
        if name == interface:
            return idx
    return 0


class SnmpTrapEmitter:
    """Process-singleton trap sink."""

    def __init__(self, *, capacity: int = RING_CAPACITY,
                 udp_host: str = TRAP_HOST, udp_port: int = TRAP_PORT,
                 udp_enabled: bool = UDP_ENABLED) -> None:
        self._ring: collections.deque[TrapRecord] = collections.deque(
            maxlen=capacity
        )
        self._lock = threading.RLock()
        self._udp_enabled = udp_enabled
        self._udp_addr = (udp_host, udp_port)
        self._sock: socket.socket | None = None

    def _ensure_socket(self) -> socket.socket:
        if self._sock is None:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        return self._sock

    def close(self) -> None:
        if self._sock is not None:
            self._sock.close()
            self._sock = None

    def tail(self, n: int = 50) -> list[TrapRecord]:
        with self._lock:
            return list(self._ring)[-n:]

    def clear(self) -> None:
        with self._lock:
            self._ring.clear()

    def __len__(self) -> int:
        return len(self._ring)

    async def emit_alarm(
        self,
        *,
        device_hostname: str,
        alarm_type: str,
        fault_id: str,
        target_interface: str | None = None,
    ) -> TrapRecord | None:
        device = get_registry().get(device_hostname)
        if device is None:
            return None
        oid, vb = _resolve_oid(device.vendor, alarm_type, fault_id)
        if oid is None:
            return None
        ifindex = _ifindex_for(device_hostname, target_interface)
        varbinds = _substitute_varbinds(
            vb, interface=target_interface, ifindex=ifindex
        )
        if not varbinds:
            varbinds = {"alarm_type": alarm_type}
            if ifindex != 0:
                varbinds["ifIndex"] = ifindex
        ts_iso = datetime.now(tz=UTC).isoformat(
            timespec="milliseconds"
        ).replace("+00:00", "Z")
        record = TrapRecord(
            ts_iso=ts_iso, source_hostname=device.hostname,
            vendor=device.vendor, fault_id=fault_id, alarm_type=alarm_type,
            target_interface=target_interface,
            trap_oid=oid, varbinds=varbinds,
        )
        with self._lock:
            self._ring.append(record)
        if self._udp_enabled:
            await self._send_udp(record)
        return record

    async def _send_udp(self, record: TrapRecord) -> None:
        # Iter 1: placeholder payload (the real pysnmp PDU encoding lands in
        # Iter 3 when the Ingest forwarder is wired). Forward as JSON so the
        # sink path is exercised end-to-end without binary MIB dependencies.
        import json
        loop = asyncio.get_running_loop()
        sock = self._ensure_socket()
        payload = json.dumps({
            "trap_oid": record.trap_oid,
            "source_hostname": record.source_hostname,
            "varbinds": record.varbinds,
            "ts": record.ts_iso,
        }).encode("utf-8")
        await loop.run_in_executor(
            None, lambda: sock.sendto(payload, self._udp_addr)
        )


_EMITTER: SnmpTrapEmitter | None = None


def get_snmp_emitter() -> SnmpTrapEmitter:
    global _EMITTER
    if _EMITTER is None:
        _EMITTER = SnmpTrapEmitter()
    return _EMITTER


def reset_snmp_emitter() -> None:
    global _EMITTER
    if _EMITTER is not None:
        _EMITTER.close()
    _EMITTER = None


__all__ = [
    "RING_CAPACITY",
    "SnmpTrapEmitter",
    "TrapRecord",
    "get_snmp_emitter",
    "reset_snmp_emitter",
]
