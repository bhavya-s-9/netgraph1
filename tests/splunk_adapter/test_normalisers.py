"""Normalise every one of the 40 v2 splunk templates → TwinEvent.

Round-5 acceptance: ITSI notable handled distinctly (composite=True), SOAR
sourcetype recognised, all vendor syslog families produce a valid TwinEvent.
"""

from __future__ import annotations

import pytest

from src.sim.splunk_emitter import all_templates, render
from src.splunk_adapter.models import NormalisationError, TwinEvent
from src.splunk_adapter.normalisers import known_sourcetypes, normalise

# Stub params sufficient for every template's format string.
_PARAMS = {
    "neighbor_ip": "10.0.0.1",
    "vrf": "default",
    "previous_state": "Established",
    "new_state": "Idle",
    "duration_established_seconds": 3600,
    "neighbor_id": "R42",
    "interface": "GigabitEthernet0/0/1",
    "process_id": 1,
    "flap_count": 5,
    "window_seconds": 60,
    "bundle_id": "Bundle-Ether1",
    "rx_power_dbm": -25.0,
    "threshold_dbm": -20.0,
    "temp_c": 78,
    "lsp_name": "PAR-LON-001",
    "backup_id": "B1",
    "policy_name": "POL-EF-001",
    "prefix": "10.10.0.0/24",
    "hostname": "PAR-PE_VPN-01",
    "uptime_seconds": 7200,
    "cpu_pct": 92,
    "threshold_pct": 80,
    "memory_pct": 88,
    "psu_id": "PSU-1",
    "fan_id": "FAN-2",
    "license_id": "LIC-CORE",
    "days_until_expiry": 14,
    "tunnel_id": "T-001",
    "site_a": "PAR-SITE-A",
    "site_b": "LON-SITE-B",
    "app_name": "office365",
    "service_id": "SVC-12345",
    "latency_ms": 120,
    "threshold_ms": 50,
    "loss_pct": 4,
    "jitter_ms": 30,
    "current_pct": 99.97,
    "minutes_to_breach": 45,
    "site_count": 3,
    "path_id": "P-XYZ",
    "carrier_id": "telia",
    "customer_id": "C-001",
    "minutes": 12,
}


def test_known_sourcetypes_cover_all_v2_templates() -> None:
    template_sourcetypes = {t.sourcetype for t in all_templates()}
    known = set(known_sourcetypes())
    missing = template_sourcetypes - known
    assert not missing, f"templates use sourcetypes the router doesn't know: {missing}"


def test_every_template_normalises() -> None:
    for tmpl in all_templates():
        ev = render(tmpl, "PAR-PE_VPN-01", _PARAMS)
        normalised: TwinEvent = normalise(ev.to_hec())
        assert normalised.device == "PAR-PE_VPN-01"
        assert normalised.sourcetype == tmpl.sourcetype
        assert normalised.code == tmpl.code


def test_itsi_notable_marked_composite() -> None:
    tmpl = next(t for t in all_templates() if t.id == "MULTI_SITE_DEGRADATION")
    ev = render(tmpl, "PAR-PE_VPN-01", _PARAMS)
    payload = ev.to_hec()
    payload["event"]["underlying_event_ids"] = ["e1", "e2", "e3"]
    normalised = normalise(payload)
    assert normalised.composite is True
    assert normalised.underlying_event_ids == ["e1", "e2", "e3"]
    assert normalised.category == "correlation"
    assert normalised.source == "itsi_notable"


def test_soar_sourcetype_recognised() -> None:
    payload = {
        "time": 1717000000,
        "host": "soar-prod-01",
        "source": "phantom",
        "sourcetype": "phantom:action_result",
        "index": "soar",
        "event": {
            "action_name": "quarantine_interface",
            "target_device": "PAR-PE_VPN-01",
            "interface": "GigabitEthernet0/0/3",
            "status": "succeeded",
            "message": "Interface shut by playbook PB-42",
            "triggering_event_ids": ["evt-001"],
        },
    }
    normalised = normalise(payload)
    assert normalised.source == "soar_action"
    assert normalised.category == "security"
    assert normalised.device == "PAR-PE_VPN-01"
    assert normalised.composite is True
    assert normalised.underlying_event_ids == ["evt-001"]


def test_site_derived_from_hostname() -> None:
    tmpl = next(t for t in all_templates() if t.id == "INTERFACE_DOWN")
    ev = render(tmpl, "LON-P-03", _PARAMS)
    normalised = normalise(ev.to_hec())
    assert normalised.site == "LON"


def test_severity_mapped() -> None:
    tmpl = next(t for t in all_templates() if t.id == "POWER_SUPPLY_FAIL")
    ev = render(tmpl, "PAR-P-01", _PARAMS)
    normalised = normalise(ev.to_hec())
    assert normalised.severity == "critical"


def test_unknown_sourcetype_raises() -> None:
    with pytest.raises(NormalisationError):
        normalise({"host": "x", "sourcetype": "fictional:format", "event": {}})


def test_missing_body_raises() -> None:
    with pytest.raises(NormalisationError):
        normalise({"host": "x", "sourcetype": "cisco:iosxr:syslog"})
