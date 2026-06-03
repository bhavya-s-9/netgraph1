"""Vendor-aware syslog emitter.

Per `docs_netgraph/03-transport_contracts.md` "Sim → Ingest: syslog". Sim
emits real-format syslog lines over UDP 514 (loopback). A small forwarder
batches and POSTs to Ingest; in Iter 1 the emitter only writes to UDP +
in-memory ring buffer — Iter 3 wires the forwarder + Ingest endpoint.

Per `01-vendor_specs.md` each vendor module supplies the syslog header
builder. Ericsson is exempt (Prometheus path; see ADR-0018 telemetry-channel
note).

Behaviour:
- `emit_alarm(device, alarm_type, fault_id, target_interface)`:
  1. Look up fault from catalogue
  2. Render the vendor-specific template body via `_render_template`
  3. Wrap with vendor `SyslogContext` and call MODEL.format_syslog
  4. Append to in-memory ring + (optionally) send UDP
- Ring buffer size capped to RING_CAPACITY; oldest dropped.
- UDP send is opt-in: set `SIM_SYSLOG_UDP_ENABLED=1` in env. Otherwise the
  emitter stays purely in-memory (default in tests + dev).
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

from src.sim.device_registry import Device, get_registry
from src.sim.scenarios.loader import fault as fault_by_id
from src.sim.vendors import get_vendor_model
from src.sim.vendors.base import FACILITY_LOCAL7, SEVERITY_BY_NAME, SyslogContext

RING_CAPACITY = 4096
SYSLOG_HOST = os.environ.get("SIM_SYSLOG_UDP_HOST", "127.0.0.1")
SYSLOG_PORT = int(os.environ.get("SIM_SYSLOG_UDP_PORT", "5514"))   # non-privileged
UDP_ENABLED = os.environ.get("SIM_SYSLOG_UDP_ENABLED", "0") == "1"


# Fault catalogue severity → RFC 5424 numeric.
_SEVERITY_TO_NUM = {
    "critical": SEVERITY_BY_NAME["critical"],  # 2
    "high":     SEVERITY_BY_NAME["error"],      # 3
    "medium":   SEVERITY_BY_NAME["warning"],    # 4
    "low":      SEVERITY_BY_NAME["notice"],     # 5
}


@dataclass(slots=True)
class SyslogRecord:
    """One emitted line + provenance metadata for tests + WS taps."""

    ts_iso: str
    device: str
    vendor: str
    fault_id: str
    alarm_type: str
    target_interface: str | None
    severity_num: int
    line: str
    extra: dict[str, Any] = field(default_factory=dict)


def _render_template(template: str, *, interface: str | None,
                     ifindex: int | None, device: Device) -> str:
    """Substitute `{interface}` / `{ifindex}` / `{hostname}` tokens."""
    return template.format(
        interface=interface or "-",
        ifindex=ifindex if ifindex is not None else 0,
        hostname=device.hostname,
    )


def _ifindex_for(device: Device, interface: str | None) -> int:
    """Stable surrogate ifIndex (position in dict). 0 if no interface."""
    if interface is None:
        return 0
    for idx, name in enumerate(device.interfaces, start=1):
        if name == interface:
            return idx
    return 0


def _ts_bsd(ts: datetime) -> str:
    day_str = f" {ts.day}" if ts.day < 10 else str(ts.day)
    return ts.strftime(f"%b {day_str} %H:%M:%S")


class SyslogEmitter:
    """Process-singleton syslog sink."""

    def __init__(self, *, capacity: int = RING_CAPACITY,
                 udp_host: str = SYSLOG_HOST,
                 udp_port: int = SYSLOG_PORT,
                 udp_enabled: bool = UDP_ENABLED) -> None:
        self._ring: collections.deque[SyslogRecord] = collections.deque(
            maxlen=capacity
        )
        self._lock = threading.RLock()
        self._sequence = 0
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

    def tail(self, n: int = 50) -> list[SyslogRecord]:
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
    ) -> SyslogRecord | None:
        """Render + dispatch one syslog line. Returns None when the device's
        vendor uses a non-syslog channel (Ericsson) or no template is
        defined for the vendor."""
        device = get_registry().get(device_hostname)
        if device is None:
            return None
        model = get_vendor_model(device.vendor)
        if model.syslog_builder is None:
            return None
        spec = fault_by_id(fault_id)
        template = spec.syslog_templates.get(device.vendor)
        if template is None:
            # Fallback to a generic body so the alarm still hits the wire.
            template = f"{alarm_type}: device={{hostname}} interface={{interface}}"
        sev_num = _SEVERITY_TO_NUM.get(spec.severity, SEVERITY_BY_NAME["info"])
        ts = datetime.now(tz=UTC)
        body = _render_template(
            template,
            interface=target_interface,
            ifindex=_ifindex_for(device, target_interface),
            device=device,
        )
        with self._lock:
            self._sequence += 1
            seq = self._sequence
        ctx = SyslogContext(
            hostname=device.hostname,
            ts_iso=ts.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            ts_bsd=_ts_bsd(ts),
            severity_num=sev_num,
            facility=FACILITY_LOCAL7,
            process_name=_vendor_process_name(device.vendor, alarm_type),
            process_pid=_vendor_process_pid(device.vendor),
            sequence=seq,
            message=body,
        )
        line = model.format_syslog(ctx)
        if line is None:
            return None
        record = SyslogRecord(
            ts_iso=ctx.ts_iso, device=device.hostname, vendor=device.vendor,
            fault_id=fault_id, alarm_type=alarm_type,
            target_interface=target_interface, severity_num=sev_num,
            line=line,
        )
        with self._lock:
            self._ring.append(record)
        if self._udp_enabled:
            await self._send_udp(line)
        return record

    async def _send_udp(self, line: str) -> None:
        loop = asyncio.get_running_loop()
        sock = self._ensure_socket()
        await loop.run_in_executor(
            None, lambda: sock.sendto(line.encode("utf-8"), self._udp_addr)
        )


_IOSXR_PROCS = {"bgp": "bgp", "ospf": "ospf", "isis": "isis"}


def _vendor_process_name(vendor: str, alarm_type: str) -> str:
    """Pick a plausible process tag for Junos / IOS-XR style headers."""
    if vendor == "juniper_junos":
        if alarm_type.startswith("bgp") or "ospf" in alarm_type:
            return "rpd"
        return "mib2d"
    if vendor == "cisco_iosxr":
        for prefix, proc in _IOSXR_PROCS.items():
            if alarm_type.startswith(prefix):
                return proc
        return ""
    return ""


def _vendor_process_pid(vendor: str) -> int:
    if vendor in ("juniper_junos", "cisco_iosxr"):
        # blake2b gives a stable digest across restarts (unlike hash() which
        # is PYTHONHASHSEED-randomized, producing a different PID every boot).
        import hashlib
        digest = int.from_bytes(
            hashlib.blake2b(vendor.encode(), digest_size=2).digest(), "big"
        )
        return 1000 + (digest & 0xFFF)
    return 0


_EMITTER: SyslogEmitter | None = None


def get_syslog_emitter() -> SyslogEmitter:
    global _EMITTER
    if _EMITTER is None:
        _EMITTER = SyslogEmitter()
    return _EMITTER


def reset_syslog_emitter() -> None:
    global _EMITTER
    if _EMITTER is not None:
        _EMITTER.close()
    _EMITTER = None


__all__ = [
    "RING_CAPACITY",
    "SyslogEmitter",
    "SyslogRecord",
    "get_syslog_emitter",
    "reset_syslog_emitter",
]
