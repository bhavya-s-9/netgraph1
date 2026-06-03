"""Syslog → NormalizedAlarm.

Per `docs_netgraph/01-vendor_specs.md` § "Syslog regex fixtures": every
vendor module supplies a parser regex with named groups (hostname,
facility, severity, mnemonic, message). This file picks the right vendor
by trying each parser in sequence; the first match wins.

Alarm-type extraction is mnemonic-driven with a small alias table mapping
vendor mnemonics → canonical alarm types from `02-primacy_table.md`.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Final

from src.ingest.types import NormalizedAlarm, Severity
from src.sim.scenarios.primacy import PRIMACY_TABLE
from src.sim.vendors import all_vendor_models
from src.sim.vendors.base import VendorModel

# RFC 5424 numeric severity → catalogue severity.
_SEVERITY_FROM_NUM: Final[dict[int, Severity]] = {
    0: "critical", 1: "critical", 2: "critical", 3: "high",
    4: "medium", 5: "medium", 6: "low", 7: "low",
}

# Vendor mnemonic → canonical alarm type. Mnemonics that don't appear here
# fall back to a lower-cased "vendor_mnemonic" form which still routes
# through dedup/correlator just with `primacy=0` evidence-only weight.
_MNEMONIC_TO_ALARM: Final[dict[str, str]] = {
    # Cisco IOS-XE / IOS-XR
    "UPDOWN":                "interface_down",
    "ADJCHANGE":             "bgp_session_drop",
    "ADJCHG":                "ospf_adjacency_loss",
    "ADJ_DOWN":              "isis_adjacency_loss",
    "OVERTEMP_ALERT":        "thermal_warn",
    "FAN_FAILURE":           "fan_fail",
    "POWER":                 "psu_fail",
    "PSU_FAIL":              "psu_fail",
    "CONFIG_I":              "config_drift",
    "LOOPPAK":               "route_loop_detected",
    "BLACKHOLE":             "blackhole_detected",
    "TUNNEL_DOWN":           "lsp_down",
    "TUNNEL_REOPT":          "te_tunnel_reoptimization",
    "LSP_DOWN":              "lsp_down",
    "LSP_REOPT":             "te_tunnel_reoptimization",
    "DAMPED":                "bgp_dampened",
    "DAMPENING":             "bgp_dampened",
    "RPKI":                  "bgp_rpki_invalid",
    "RPKI_VALIDATION":       "bgp_rpki_invalid",
    "PREFIX_LEAK":           "blackhole_detected",
    "LSA_FLOOD_HIGH":        "ospf_lsa_flood",
    "FLOOD_WAR":             "ospf_lsa_flood",
    # Nokia SR-OS event names
    "tmnxPortStateChangeProcessed": "interface_down",
    "tmnxEqPortTransceiverLowRxPower": "transceiver_low_power",
    "tmnxEqCardStatusChange": "linecard_down",
    "vRtrIsisAdjacencyStateChange": "isis_adjacency_loss",
    "bgpPeerDown":           "bgp_session_drop",
    # Juniper Junos tags
    "SNMP_TRAP_LINK_DOWN":   "interface_down",
    "SNMP_TRAP_LINK_UP":     "interface_up",
    "RPD_BGP_NEIGHBOR_STATE_CHANGED": "bgp_session_drop",
    "RPD_OSPF_NBRDOWN":      "ospf_adjacency_loss",
    "RPD_ISIS_ADJDOWN":      "isis_adjacency_loss",
    "RPD_BGP_ROUTE_DAMPED":  "bgp_dampened",
    "CHASSISD_FRU_OFFLINE_NOTICE": "linecard_down",
    "RPD_MPLS_LSP_DOWN":     "lsp_down",
    "RPD_MPLS_LSP_REOPT":    "te_tunnel_reoptimization",
    "UI_COMMIT":             "config_drift",
    # Huawei VRP mnemonics
    "LINK_STATE":            "interface_down",
    "STATE_CHG":             "bgp_session_drop",
    "STATE_CHG_NOTIFY":      "bgp_session_drop",
    "NBR_CHG":               "ospf_adjacency_loss",
    "ADJ_CHG":               "isis_adjacency_loss",
    "HW_OVERTEMP":           "thermal_warn",
    "CFGCHANGED":            "config_drift",
    "CONFIG_CHANGE":         "config_drift",
    # Cisco IOS-XR variants
    "LSP_REOPT_DONE":        "te_tunnel_reoptimization",
}


def _alarm_type_from_mnemonic(mnemonic: str) -> str:
    """Look up canonical alarm type; fall back to a normalised raw mnemonic."""
    canonical = _MNEMONIC_TO_ALARM.get(mnemonic)
    if canonical is not None:
        return canonical
    # Strip vendor noise + lowercase. Unknown mnemonics are rare; treat as
    # evidence-only (primacy 0).
    return f"vendor_{re.sub(r'[^A-Z0-9_]', '_', mnemonic).lower()}"


def _severity_from_match(match: re.Match[str], default: Severity = "medium"
                         ) -> tuple[Severity, int]:
    """Read RFC 5424 severity from `pri` or `severity` capture groups."""
    sev_raw: int | None = None
    groups = match.groupdict()
    if "severity" in groups and groups["severity"] is not None:
        try:
            sev_raw = int(groups["severity"])
        except ValueError:
            sev_raw = None
    if sev_raw is None and "pri" in groups and groups["pri"] is not None:
        try:
            sev_raw = int(groups["pri"]) & 0x7
        except ValueError:
            sev_raw = None
    if sev_raw is None:
        return default, 4
    return _SEVERITY_FROM_NUM.get(sev_raw, default), sev_raw


def _match_with_vendor(line: str) -> tuple[VendorModel, re.Match[str]] | None:
    for model in all_vendor_models():
        if model.syslog_parser is None:
            continue
        m = model.syslog_parser.match(line)
        if m is not None:
            return model, m
    return None


def normalize_syslog_line(
    line: str,
    *,
    received_at: datetime | None = None,
    tenant_id: str | None = None,
) -> NormalizedAlarm | None:
    """Parse one wire line; return None if no vendor regex matches."""
    matched = _match_with_vendor(line)
    if matched is None:
        return None
    model, m = matched
    groups = m.groupdict()
    hostname = groups.get("hostname") or "unknown"
    mnemonic = (
        groups.get("mnemonic")
        or groups.get("event_name")
        or groups.get("tag")
        or "GENERIC"
    )
    severity, _sev_num = _severity_from_match(m)
    alarm_type = _alarm_type_from_mnemonic(mnemonic)
    primacy = PRIMACY_TABLE.get(alarm_type, 0)
    # Subject (Nokia `[Port 1/1/c1]`) can carry the interface name;
    # message body is the next fallback.
    interface = (
        _extract_subject_interface(groups.get("subject"))
        or _extract_interface(groups.get("message", ""))
    )
    return NormalizedAlarm.new(
        device=hostname,
        alarm_type=alarm_type,
        severity=severity,
        primacy=primacy,
        interface=interface,
        source_protocol="syslog",
        probable_cause=mnemonic,
        raw_payload={
            "vendor": model.vendor_id,
            "mnemonic": mnemonic,
            "message": groups.get("message", ""),
            "line": line,
        },
        tenant_id=tenant_id,
        detected_at=received_at,
    )


_IFACE_PATTERNS: Final[tuple[re.Pattern[str], ...]] = (
    re.compile(r"interface\s+([A-Za-z][\w/\-]+)", re.IGNORECASE),
    re.compile(r"\[Port\s+([\w/\-]+)\]"),
    re.compile(r"ifName\s+([\w/\-]+)"),
    re.compile(r"on\s+([A-Za-z][\w/\-]+)", re.IGNORECASE),
)


def _extract_interface(message: str) -> str | None:
    """Best-effort interface-name extraction from the message body."""
    for pat in _IFACE_PATTERNS:
        m = pat.search(message)
        if m:
            return m.group(1)
    return None


_SUBJECT_PORT_RE: Final[re.Pattern[str]] = re.compile(r"^Port\s+(\S+)$")


def _extract_subject_interface(subject: str | None) -> str | None:
    """Pull `Port 1/1/c1` style from Nokia subject groups."""
    if subject is None:
        return None
    m = _SUBJECT_PORT_RE.match(subject)
    if m:
        return m.group(1)
    return None


__all__ = ["normalize_syslog_line"]
