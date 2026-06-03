"""Normalizer unit tests."""

from __future__ import annotations

import pytest

from src.ingest.normalizers import (
    normalize_gnmi_update,
    normalize_snmp_trap,
    normalize_syslog_line,
)


@pytest.mark.fast
def test_syslog_cisco_iosxe_link_down() -> None:
    line = (
        "<187>Mar  5 14:32:11 PE-FRA-03 : %LINK-3-UPDOWN: "
        "Interface GigabitEthernet0/0/1, changed state to down"
    )
    alarm = normalize_syslog_line(line)
    assert alarm is not None
    assert alarm.device == "PE-FRA-03"
    assert alarm.alarm_type == "interface_down"
    assert alarm.primacy == 90
    assert alarm.interface == "GigabitEthernet0/0/1"
    assert alarm.severity == "high"
    assert alarm.source_protocol == "syslog"


@pytest.mark.fast
def test_syslog_nokia_port_state_change() -> None:
    line = (
        "<187>Mar  5 14:32:11 PE-PAR-01 472 Base PORT-3-tmnxPortStateChangeProcessed "
        "[Port 1/1/c1]: Port state changed to down"
    )
    alarm = normalize_syslog_line(line)
    assert alarm is not None
    assert alarm.device == "PE-PAR-01"
    assert alarm.alarm_type == "interface_down"
    assert alarm.interface == "1/1/c1"


@pytest.mark.fast
def test_syslog_junos_bgp_down() -> None:
    line = (
        "<187>2026-03-05T14:32:11.123Z PE-AMS-04 rpd[1453]: "
        "RPD_BGP_NEIGHBOR_STATE_CHANGED: BGP peer 10.0.2.5 (External AS 65010) "
        "changed state from Established to Idle (event HoldTime)"
    )
    alarm = normalize_syslog_line(line)
    assert alarm is not None
    assert alarm.alarm_type == "bgp_session_drop"
    assert alarm.primacy == 55
    assert alarm.device == "PE-AMS-04"


@pytest.mark.fast
def test_syslog_unknown_vendor_returns_none() -> None:
    assert normalize_syslog_line("this is not a syslog line") is None


@pytest.mark.fast
def test_snmp_link_down() -> None:
    trap = {
        "trap_oid": "1.3.6.1.6.3.1.1.5.3",
        "source_hostname": "PE-FRA-03",
        "varbinds": {"ifName": "Gig0/0/1", "ifOperStatus": 2},
    }
    alarm = normalize_snmp_trap(trap)
    assert alarm is not None
    assert alarm.alarm_type == "interface_down"
    assert alarm.interface == "Gig0/0/1"
    assert alarm.source_protocol == "snmp"


@pytest.mark.fast
def test_snmp_unknown_oid_evidence_only() -> None:
    trap = {
        "trap_oid": "1.2.3.4.5",
        "source_hostname": "PE-X",
        "varbinds": {},
    }
    alarm = normalize_snmp_trap(trap)
    assert alarm is not None
    assert alarm.alarm_type.startswith("vendor_oid_")
    assert alarm.primacy == 0
    assert alarm.severity == "low"


@pytest.mark.fast
def test_snmp_missing_fields_returns_none() -> None:
    assert normalize_snmp_trap({"varbinds": {}}) is None
    assert normalize_snmp_trap({"trap_oid": "1.2", "varbinds": {}}) is None


@pytest.mark.fast
def test_gnmi_interface_down() -> None:
    update = {
        "device": "PE-FRA-03",
        "path": "/interfaces/interface[name=Gig0/0/1]/state/oper-status",
        "value": "DOWN",
    }
    alarm = normalize_gnmi_update(update)
    assert alarm is not None
    assert alarm.alarm_type == "interface_down"
    assert alarm.interface == "Gig0/0/1"


@pytest.mark.fast
def test_gnmi_bgp_session_drop() -> None:
    update = {
        "device": "P-LON-02",
        "path": (
            "/network-instances/network-instance[name=default]/"
            "protocols/protocol[identifier=BGP]/bgp/"
            "neighbors/neighbor[neighbor-address=10.0.1.2]/state/session-state"
        ),
        "value": "IDLE",
    }
    alarm = normalize_gnmi_update(update)
    assert alarm is not None
    assert alarm.alarm_type == "bgp_session_drop"


@pytest.mark.fast
def test_gnmi_counter_path_returns_none() -> None:
    # Counter paths flow to historian, not alarms.
    update = {
        "device": "PE-X",
        "path": "/interfaces/interface[name=Gig0/0/1]/state/in-octets",
        "value": 12345,
    }
    assert normalize_gnmi_update(update) is None


@pytest.mark.fast
def test_gnmi_ericsson_amf_overload() -> None:
    update = {
        "device": "AMF-PAR-01",
        "path": "/5gc/amf[id=amf-instance-01]/state/overload",
        "value": 1,
    }
    alarm = normalize_gnmi_update(update)
    assert alarm is not None
    assert alarm.alarm_type == "amf_overload"
