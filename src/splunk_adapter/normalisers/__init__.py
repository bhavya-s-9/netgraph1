"""Sourcetype router — picks the right normaliser per Splunk HEC sourcetype.

Each normaliser is a callable `(raw: dict) -> TwinEvent` that accepts an
HEC-shaped payload and emits a canonical TwinEvent. ITSI notable and SOAR
have distinct paths because they collapse many underlying events into one
composite — treating them as raw doubles correlation work.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from src.splunk_adapter.models import NormalisationError, TwinEvent
from src.splunk_adapter.normalisers.itsi import normalise_itsi
from src.splunk_adapter.normalisers.snmp_trap import normalise_snmp_trap
from src.splunk_adapter.normalisers.soar import normalise_soar
from src.splunk_adapter.normalisers.synthetic import normalise_synthetic
from src.splunk_adapter.normalisers.vendor_syslog import normalise_vendor_syslog
from src.splunk_adapter.normalisers.vmanage import normalise_vmanage

Normaliser = Callable[[dict[str, Any]], TwinEvent]

_ROUTES: dict[str, Normaliser] = {
    # Vendor syslog — same shape, vendor-specific facility/code vocab.
    "cisco:iosxr:syslog": normalise_vendor_syslog,
    "cisco:ios:syslog": normalise_vendor_syslog,
    "juniper:junos:syslog": normalise_vendor_syslog,
    "nokia:sros:syslog": normalise_vendor_syslog,
    # SNMP traps — different envelope, same destination shape.
    "snmp:trap": normalise_snmp_trap,
    # SD-WAN controllers.
    "vendor:vmanage:event": normalise_vmanage,
    # Synthetic / SLA probe breaches.
    "synthetic_monitoring": normalise_synthetic,
    # ITSI notable — composite, distinct path.
    "splunk:itsi:notable": normalise_itsi,
    # SOAR / Phantom action results.
    "phantom:action_result": normalise_soar,
    "soar:playbook:run": normalise_soar,
}


def known_sourcetypes() -> tuple[str, ...]:
    return tuple(_ROUTES.keys())


def normalise(raw: dict[str, Any]) -> TwinEvent:
    """Dispatch to the per-sourcetype normaliser; raise if unknown."""
    sourcetype = raw.get("sourcetype")
    if not isinstance(sourcetype, str):
        raise NormalisationError("payload missing 'sourcetype'")
    fn = _ROUTES.get(sourcetype)
    if fn is None:
        raise NormalisationError(f"no normaliser for sourcetype {sourcetype!r}")
    return fn(raw)


__all__ = ["Normaliser", "known_sourcetypes", "normalise"]
