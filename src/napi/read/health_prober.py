"""Synthetic-probe generator + result synthesis.

In v2 this synthesises probe outcomes from sim state — there is no real
ICMP/TWAMP traffic on the wire. The contract is:

  probe(service, vantage_pop) → ProbeResult { verdict, rtt_ms, loss_pct, ...}

Audit gap #23 — maintenance-window awareness. When the service's endpoints
or path-devices are under a scheduled maintenance window, the probe returns
`verdict="maintenance"` rather than reporting the outage as a real fault.
Downstream state-machine treats this as a pause, not a transition.

Audit gap #24 — topology-driven outcomes. A `LinkFaultInjector` lets tests
mark links as down/degraded; if any link on the service's path is in fault
the probe inherits that verdict. This means Phase 2 solver work can drive
the prober without each test calling the per-service injector.

Round-5 mappings retained:
  - DSCP per service class (EF / AF3x / DF)
  - Probe type per service class (TWAMP / ICMP / TCP / DX_VISIBILITY)
  - Cloud Connect → DX_VISIBILITY rather than TWAMP/ICMP
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

from src.twin.store.maintenance import (
    device_under_maintenance,
    link_under_maintenance,
)
from src.twin.store.service_health import ProbeVerdict

ProbeType = Literal["ICMP", "TWAMP", "TCP_CONNECT", "DX_VISIBILITY"]


DSCP_BY_CLASS: dict[str, str] = {
    "real_time": "EF",
    "business_talk_voice": "EF",
    "critical_data": "AF31",
    "cloud_connect_premium": "AF31",
    "regulatory_sovereign": "AF31",
    "business_data": "AF21",
    "iot_telemetry": "AF11",
    "standard": "DF",
    "best_effort": "DF",
}


PROBE_TYPE_BY_CLASS: dict[str, ProbeType] = {
    "real_time": "TWAMP",
    "business_talk_voice": "TWAMP",
    "critical_data": "TWAMP",
    "cloud_connect_premium": "DX_VISIBILITY",
    "cloud_connect": "DX_VISIBILITY",
    "regulatory_sovereign": "TWAMP",
    "business_data": "TWAMP",
    "iot_telemetry": "ICMP",
    "standard": "ICMP",
    "best_effort": "ICMP",
}


def dscp_for(service_class: str) -> str:
    return DSCP_BY_CLASS.get(service_class, "DF")


def probe_type_for(service_class: str, *, has_cloud_endpoint: bool = False) -> ProbeType:
    if has_cloud_endpoint:
        return "DX_VISIBILITY"
    return PROBE_TYPE_BY_CLASS.get(service_class, "ICMP")


@dataclass(frozen=True, slots=True)
class ProbeResult:
    service_id: str
    vantage: str
    probe_type: ProbeType
    dscp: str
    verdict: ProbeVerdict
    rtt_ms: float
    loss_pct: float
    jitter_ms: float
    measured_at: datetime
    reason: str | None = None  # e.g. "maintenance:device:PAR-PE_VPN-01"


@dataclass
class FaultInjector:
    """Per-service forced verdict. Used by tests + admin scenarios."""

    _services_degraded: set[str] = field(default_factory=set)
    _services_down: set[str] = field(default_factory=set)

    def degrade_service(self, service_id: str) -> None:
        self._services_degraded.add(service_id)

    def down_service(self, service_id: str) -> None:
        self._services_down.add(service_id)

    def heal_service(self, service_id: str) -> None:
        self._services_degraded.discard(service_id)
        self._services_down.discard(service_id)

    def reset(self) -> None:
        self._services_degraded.clear()
        self._services_down.clear()

    def state_of(self, service_id: str) -> ProbeVerdict:
        if service_id in self._services_down:
            return "red"
        if service_id in self._services_degraded:
            return "yellow"
        return "green"


@dataclass
class LinkFaultInjector:
    """Audit gap #24 — link-level injection. The probe walks the service path
    and inherits the worst link state, so scenarios like "saturate link X"
    propagate to the right set of services automatically."""

    _down_links: set[str] = field(default_factory=set)
    _degraded_links: set[str] = field(default_factory=set)
    _down_devices: set[str] = field(default_factory=set)

    def down_link(self, link_id: str) -> None:
        self._down_links.add(link_id)

    def degrade_link(self, link_id: str) -> None:
        self._degraded_links.add(link_id)

    def down_device(self, hostname: str) -> None:
        self._down_devices.add(hostname)

    def heal_link(self, link_id: str) -> None:
        self._down_links.discard(link_id)
        self._degraded_links.discard(link_id)

    def heal_device(self, hostname: str) -> None:
        self._down_devices.discard(hostname)

    def reset(self) -> None:
        self._down_links.clear()
        self._degraded_links.clear()
        self._down_devices.clear()

    def path_verdict(
        self,
        link_ids: tuple[str, ...],
        device_hostnames: tuple[str, ...],
    ) -> tuple[ProbeVerdict, str | None]:
        for link_id in link_ids:
            if link_id in self._down_links:
                return "red", f"link_down:{link_id}"
        for hostname in device_hostnames:
            if hostname in self._down_devices:
                return "red", f"device_down:{hostname}"
        for link_id in link_ids:
            if link_id in self._degraded_links:
                return "yellow", f"link_degraded:{link_id}"
        return "green", None


_FAULTS = FaultInjector()
_LINK_FAULTS = LinkFaultInjector()


def fault_injector() -> FaultInjector:
    return _FAULTS


def link_fault_injector() -> LinkFaultInjector:
    return _LINK_FAULTS


def _stable_jitter(seed: str) -> float:
    h = hashlib.sha256(seed.encode("utf-8")).digest()
    raw = int.from_bytes(h[:4], "big") / 0xFFFFFFFF
    return round(0.5 + raw * 4.0, 2)


def _stable_rtt(seed: str, base_ms: float) -> float:
    h = hashlib.sha256((seed + ":rtt").encode("utf-8")).digest()
    raw = int.from_bytes(h[:4], "big") / 0xFFFFFFFF
    return round(base_ms + raw * 5.0, 2)


def _maintenance_reason(
    devices: tuple[str, ...],
    link_ids: tuple[str, ...],
    when: datetime,
) -> str | None:
    """Returns a reason string if any device/link on the path is in active
    maintenance — caller turns this into a `verdict='maintenance'`."""
    # Normalise: maintenance store uses naive datetimes; strip tz.
    moment = when.replace(tzinfo=None) if when.tzinfo is not None else when
    try:
        for d in devices:
            w = device_under_maintenance(d, moment)
            if w is not None:
                return f"maintenance:device:{d}:{w.id}"
        for link_id in link_ids:
            w = link_under_maintenance(link_id, moment)
            if w is not None:
                return f"maintenance:link:{link_id}:{w.id}"
    except Exception:
        # If the maintenance store cannot be loaded (e.g. no YAML in tests),
        # silently skip — never let maintenance-check break the prober.
        return None
    return None


def probe(
    *,
    service_id: str,
    service_class: str,
    vantage_pop: str,
    base_rtt_ms: float = 12.0,
    has_cloud_endpoint: bool = False,
    measured_at: datetime | None = None,
    path_link_ids: tuple[str, ...] = (),
    path_device_hostnames: tuple[str, ...] = (),
) -> ProbeResult:
    moment = measured_at or datetime.now(UTC)
    ptype = probe_type_for(service_class, has_cloud_endpoint=has_cloud_endpoint)
    dscp = dscp_for(service_class)

    # Audit gap #23: maintenance check first.
    maintenance_reason = _maintenance_reason(
        path_device_hostnames, path_link_ids, moment
    )
    if maintenance_reason is not None:
        return ProbeResult(
            service_id=service_id,
            vantage=vantage_pop,
            probe_type=ptype,
            dscp=dscp,
            verdict="maintenance",
            rtt_ms=0.0,
            loss_pct=0.0,
            jitter_ms=0.0,
            measured_at=moment,
            reason=maintenance_reason,
        )

    forced = _FAULTS.state_of(service_id)
    seed = f"{service_id}:{vantage_pop}:{int(moment.timestamp() // 60)}"
    rtt = _stable_rtt(seed, base_rtt_ms)
    jitter = _stable_jitter(seed)
    reason: str | None = None

    # Audit gap #24: link-fault inheritance comes ahead of per-service
    # fault injection — link state is the higher-order signal.
    link_verdict, link_reason = _LINK_FAULTS.path_verdict(
        path_link_ids, path_device_hostnames
    )

    if forced == "red" or link_verdict == "red":
        verdict: ProbeVerdict = "red"
        loss = 100.0
        rtt += 200.0
        reason = link_reason or "service_fault_injected"
    elif forced == "yellow" or link_verdict == "yellow":
        verdict = "yellow"
        loss = 8.0
        rtt += 50.0
        reason = link_reason or "service_degraded_injected"
    else:
        verdict = "green"
        loss = round(_stable_jitter(seed + ":loss") / 100, 4)

    return ProbeResult(
        service_id=service_id,
        vantage=vantage_pop,
        probe_type=ptype,
        dscp=dscp,
        verdict=verdict,
        rtt_ms=rtt,
        loss_pct=loss,
        jitter_ms=jitter,
        measured_at=moment,
        reason=reason,
    )
