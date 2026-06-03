"""5G Core (6) + Configuration (2) + Optical (3) faults.

Source: `02-fault_catalogue_seed.md` entries 45-55."""

from __future__ import annotations

from typing import Any

from src.sim.scenarios.catalogue_physical import ALL_VENDORS


def five_g_core_faults() -> list[dict[str, Any]]:
    return [
        {
            "fault_id": "amf_overload",
            "category": "5G Core", "severity": "critical", "urgency": "immediate",
            "affected_layer": "5G",
            "applicable_roles": ("AMF",),
            "applicable_vendors": ("ericsson",),
            "primary_alarm": {"type": "amf_overload", "target": "primary", "primacy": 50},
            "cascade": (
                {"delay_ms": 1000, "alarm": "n1_nas_reject_spike", "target": "primary", "primacy": 35},
            ),
            "recovery_cascade": (
                {"delay_ms": 0, "alarm": "amf_normal", "target": "primary", "primacy": 5},
                {"delay_ms": 2000, "alarm": "n1_nas_reject_normal", "target": "primary", "primacy": 5},
            ),
            "snmp_oids": (),
            "syslog_templates": {
                "ericsson": "AMF/{nf_id}: AMF_OVERLOAD CRITICAL [excessiveResourceConsumption]: N1 NAS rejection rate {pct}% exceeds threshold; CPU at {cpu_pct}%",
            },
            "gnmi_paths": (
                "/5gc/amf[id={amf_id}]/state/registration-rate",
                "/5gc/amf[id={amf_id}]/state/cpu-utilisation",
            ),
            "intent_for_resolution": "enable_amf_overload_control",
            "agent_fixable": "yes", "duration_model": "persistent",
            "specification_refs": ("3GPP TS 23.501 §5.19", "3GPP TS 29.518"),
            "description": "AMF instance overloaded — N1 NAS registration rejection rate rising; CPU saturated. Activate overload control to throttle UE registration rate.",
        },
        {
            "fault_id": "smf_session_failure",
            "category": "5G Core", "severity": "high", "urgency": "immediate",
            "affected_layer": "5G",
            "applicable_roles": ("SMF",),
            "applicable_vendors": ("ericsson",),
            "primary_alarm": {"type": "smf_session_fail", "target": "primary", "primacy": 50},
            "cascade": (
                {"delay_ms": 5000, "alarm": "pdu_session_drop_spike", "target": "primary", "primacy": 30},
            ),
            "recovery_cascade": (
                {"delay_ms": 0, "alarm": "smf_normal", "target": "primary", "primacy": 5},
                {"delay_ms": 3000, "alarm": "pdu_session_normal", "target": "primary", "primacy": 5},
            ),
            "snmp_oids": (),
            "syslog_templates": {
                "ericsson": "SMF/{nf_id}: SMF_SESSION_FAILURE MAJOR [pduSessionFailure]: Session establishment failure rate {pct}% over {window}",
            },
            "gnmi_paths": ("/5gc/smf[id={smf_id}]/state/session-establishment-success-rate",),
            "intent_for_resolution": "manual_escalation",
            "agent_fixable": "partial", "duration_model": "persistent",
            "specification_refs": ("3GPP TS 23.501", "3GPP TS 23.502"),
            "description": "PDU session establishment failures spiking. Affects new 5G data service activation. Investigate UPF reachability, charging, policy backends.",
        },
        {
            "fault_id": "upf_dataplane_drop",
            "category": "5G Core", "severity": "critical", "urgency": "immediate",
            "affected_layer": "5G",
            "applicable_roles": ("UPF",),
            # Ericsson-only per doc-consistency pass (2026-05-28); aligns with
            # `01-vendor_specs.md` Ericsson-only 5G + `intent_catalogue.md`.
            "applicable_vendors": ("ericsson",),
            "primary_alarm": {"type": "upf_dataplane_drop", "target": "primary", "primacy": 60},
            "cascade": ({"delay_ms": 60000, "alarm": "network_slice_breach",
                        "target": "slices_via_upf", "primacy": 30},),
            "recovery_cascade": ({"delay_ms": 0, "alarm": "upf_dataplane_normal", "target": "primary", "primacy": 5},),
            "snmp_oids": (),
            "syslog_templates": {
                "ericsson": "UPF/{nf_id}: UPF_DATAPLANE_DROP CRITICAL [packetDropExcess]: GTP-U drop rate {pct}% on N3",
            },
            "gnmi_paths": ("/5gc/upf[id={upf_id}]/state/gtp-u-drops-per-sec",),
            "intent_for_resolution": "manual_escalation",
            "agent_fixable": "yes", "duration_model": "persistent",
            "specification_refs": ("3GPP TS 29.281",),
            "description": "UPF user-plane packet drops. GTP-U error counter rising. Direct customer-visible 5G data service degradation.",
        },
        {
            "fault_id": "nrf_service_unavailable",
            "category": "5G Core", "severity": "critical", "urgency": "immediate",
            "affected_layer": "5G",
            "applicable_roles": ("NRF",),
            "applicable_vendors": ("ericsson",),
            "primary_alarm": {"type": "nrf_unavailable", "target": "primary", "primacy": 70},
            "cascade": ({"delay_ms": 45000, "alarm": "smf_session_fail",
                        "target": "all_smf_instances", "primacy": 50},),
            "recovery_cascade": ({"delay_ms": 0, "alarm": "nrf_available", "target": "primary", "primacy": 5},),
            "snmp_oids": (),
            "syslog_templates": {
                "ericsson": "NRF/{nf_id}: NRF_UNAVAILABLE CRITICAL [discoveryFailure]: NF discovery success rate {pct}% — registry possibly down",
            },
            "gnmi_paths": (
                "/5gc/nrf[id={nrf_id}]/state/health",
                "/5gc/nrf[id={nrf_id}]/state/lookup-success-rate",
            ),
            "intent_for_resolution": "manual_escalation",
            "agent_fixable": "yes", "duration_model": "persistent",
            "cve_references": ("CVE-2021-21285",),
            "specification_refs": ("3GPP TS 29.510",),
            "description": "NRF service discovery failing. All 5G NFs depend on NRF lookups — cascade-wide failure imminent if NRF persistently unavailable.",
        },
        {
            "fault_id": "ausf_auth_failure",
            "category": "5G Core", "severity": "high", "urgency": "immediate",
            "affected_layer": "5G",
            "applicable_roles": ("AUSF",),
            "applicable_vendors": ("ericsson",),
            "primary_alarm": {"type": "ausf_auth_fail_rate", "target": "primary", "primacy": 45},
            "cascade": (
                {"delay_ms": 2000, "alarm": "registration_reject_spike", "target": "slice_members", "primacy": 30},
            ),
            "recovery_cascade": (
                {"delay_ms": 0, "alarm": "ausf_normal", "target": "primary", "primacy": 5},
                {"delay_ms": 3000, "alarm": "registration_reject_normal", "target": "slice_members", "primacy": 5},
            ),
            "snmp_oids": (),
            "syslog_templates": {
                "ericsson": "AUSF/{nf_id}: AUSF_AUTH_FAIL MAJOR [5gAkaRejection]: Authentication reject rate {pct}%",
            },
            "gnmi_paths": ("/5gc/ausf[id={ausf_id}]/state/auth-failure-rate",),
            "intent_for_resolution": "manual_escalation",
            "agent_fixable": "partial", "duration_model": "persistent",
            "specification_refs": ("3GPP TS 33.501", "3GPP TS 29.509"),
            "description": "5G AKA authentication rejection rate spiking. Possible credential database issue, UDM backend fault, or coordinated SIM-related attack.",
        },
        {
            "fault_id": "network_slice_breach",
            "category": "5G Core", "severity": "high", "urgency": "immediate",
            "affected_layer": "5G",
            "applicable_roles": ("NSSF", "AMF", "SMF", "UPF"),
            "applicable_vendors": ("ericsson",),
            "primary_alarm": {"type": "slice_sla_breach", "target": "primary", "primacy": 30},
            "cascade": (
                {"delay_ms": 200, "alarm": "slice_qos_violation", "target": "slice_members", "primacy": 25},
            ),
            "recovery_cascade": (
                {"delay_ms": 0, "alarm": "slice_sla_restored", "target": "primary", "primacy": 5},
                {"delay_ms": 1500, "alarm": "slice_qos_normal", "target": "slice_members", "primacy": 5},
            ),
            "snmp_oids": (),
            "syslog_templates": {
                "ericsson": "NSSF/{nf_id}: SLICE_SLA_BREACH MAJOR [sliceQosViolation]: Slice {snssai} latency {latency_ms}ms exceeds target {target_ms}ms; affecting {n_customers} subscribers",
            },
            "gnmi_paths": ("/5gc/network-slices/slice[snssai={snssai}]/state/qos-violation",),
            "intent_for_resolution": "manual_escalation",
            "agent_fixable": "yes", "duration_model": "persistent",
            "specification_refs": ("3GPP TS 28.530", "3GPP TS 28.554"),
            "description": "Network slice KPI breach. Slice falling below contractual SLA on latency, throughput, or reliability. Customer-impacting; SLA credit calculation triggered.",
        },
    ]


def configuration_faults() -> list[dict[str, Any]]:
    return [
        {
            "fault_id": "config_drift",
            "category": "Configuration", "severity": "medium", "urgency": "standard",
            "affected_layer": "Config",
            "applicable_roles": ("P", "PE", "CE", "RR", "AGG_SW", "ROADM", "MGMT_SW"),
            "applicable_vendors": ALL_VENDORS,
            "primary_alarm": {"type": "config_drift_detected", "target": "primary",
                              "primacy": 15, "detection": "golden_diff"},
            "cascade": (),
            "recovery_cascade": ({"delay_ms": 0, "alarm": "config_aligned", "target": "primary", "primacy": 5},),
            "snmp_oids": (),
            "syslog_templates": {
                "cisco_iosxe": "%SYS-5-CONFIG_I: Configured from console by {user}",
                "cisco_iosxr": "%MGBL-CONFIG-5-COMMIT : Commit from user {user} on terminal {tty}",
                "nokia_sros": "SYSTEM-5-tmnxConfigCommit [User {user}]: Configuration committed",
                "juniper_junos": "mgd: UI_COMMIT: User '{user}' performed commit from {src}",
                "huawei_vrp": "%%01CFM/5/CONFIG_CHANGE(l): Configuration changed by user {user}.",
            },
            "gnmi_paths": ("/system/state/config-hash",),
            "intent_for_resolution": "rollback_to_golden",
            "agent_fixable": "yes", "duration_model": "persistent",
            "description": "Running configuration differs from last-known-good (golden) baseline. Detected by config-management agent diff. May be benign (cosmetic) or risky (security/routing change).",
        },
        {
            "fault_id": "unauthorized_config_change",
            "category": "Configuration", "severity": "high", "urgency": "immediate",
            "affected_layer": "Config",
            "applicable_roles": ("P", "PE", "CE", "RR", "AGG_SW", "ROADM", "MGMT_SW"),
            "applicable_vendors": ALL_VENDORS,
            "primary_alarm": {"type": "unauthorized_commit", "target": "primary", "primacy": 60},
            "cascade": (),
            "recovery_cascade": ({"delay_ms": 0, "alarm": "config_reviewed", "target": "primary", "primacy": 5},),
            "snmp_oids": (),
            "syslog_templates": {
                "cisco_iosxe": "%PARSER-5-CFGLOG_LOGGEDCMD: User:{user}  logged command:{command}",
                "cisco_iosxr": "%MGBL-CONFIG-5-COMMIT_UNAUTHORIZED : Commit by unexpected user {user}",
                "nokia_sros": "SYSTEM-4-tmnxConfigUnauth [User {user}]: Configuration commit from unexpected source",
                "juniper_junos": "mgd: UI_COMMIT: User '{user}' performed commit from {src} OUTSIDE CHANGE WINDOW",
                "huawei_vrp": "%%01CFM/4/UNAUTH_CHANGE(l): Configuration change by user {user} outside approved window.",
            },
            "gnmi_paths": ("/system/state/last-commit-actor",),
            "intent_for_resolution": "rollback_to_golden",
            "agent_fixable": "partial", "duration_model": "persistent",
            "cve_references": ("CVE-2018-0156",),
            "description": "Configuration commit from unexpected user, source, or outside an approved change window. Security event — possible insider or compromised credentials.",
        },
    ]


def optical_faults() -> list[dict[str, Any]]:
    return [
        {
            "fault_id": "roadm_optical_loss",
            "category": "Optical", "severity": "critical", "urgency": "immediate",
            "affected_layer": "Optical",
            "applicable_roles": ("ROADM",),
            "applicable_vendors": ("nokia_sros",),
            "primary_alarm": {"type": "optical_signal_loss", "target": "primary", "primacy": 90},
            "cascade": ({"delay_ms": 100, "alarm": "interface_down", "target": "clients_on_wavelength", "primacy": 90},),
            "recovery_cascade": ({"delay_ms": 0, "alarm": "optical_signal_restored", "target": "primary", "primacy": 5},),
            "snmp_oids": ({"vendor": "nokia_sros", "oid": "1.3.6.1.4.1.6527.6.1.5",
                            "varbinds": {"opticalChannel": "<CHANNEL>", "powerDbm": -40}},),
            "syslog_templates": {
                "nokia_sros": "OTU-1-tmnxOpticalSignalLoss [Channel {channel}]: Signal loss on port {port}, wavelength {freq}",
            },
            "gnmi_paths": ("/terminal-device/logical-channels/channel[index={channel}]/state/oper-status",),
            "intent_for_resolution": "manual_escalation",
            "agent_fixable": "partial", "duration_model": "persistent",
            "specification_refs": ("ITU-T G.671", "ITU-T G.798"),
            "description": "ROADM optical channel signal loss. Wavelength carrying transit traffic dropped. Protection-switching activates if configured.",
        },
        {
            "fault_id": "amp_gain_fail",
            "category": "Optical", "severity": "high", "urgency": "standard",
            "affected_layer": "Optical",
            "applicable_roles": ("ROADM",),
            "applicable_vendors": ("nokia_sros",),
            "primary_alarm": {"type": "amplifier_gain_fault", "target": "primary", "primacy": 60},
            "cascade": ({"delay_ms": 300000, "alarm": "optical_signal_loss", "target": "primary",
                        "primacy": 90, "conditional": "signal_degradation_continues"},),
            "recovery_cascade": ({"delay_ms": 0, "alarm": "amplifier_normal", "target": "primary", "primacy": 5},),
            "snmp_oids": ({"vendor": "nokia_sros", "oid": "1.3.6.1.4.1.6527.6.1.6", "varbinds": {"amplifierId": "<AMP>"}},),
            "syslog_templates": {
                "nokia_sros": "OPTICAL-2-tmnxAmpGainFault [Amp {amp_id}]: Gain control fault",
            },
            "gnmi_paths": ("/terminal-device/optical-amplifiers/amplifier[name={amp_id}]/state",),
            "intent_for_resolution": "manual_escalation",
            "agent_fixable": "no", "duration_model": "cascading",
            "specification_refs": ("ITU-T G.798",),
            "description": "Optical amplifier gain control failure. Signal-to-noise ratio degrading downstream; bit error rate rises. Field replacement required.",
        },
        {
            "fault_id": "dwdm_wavelength_drift",
            "category": "Optical", "severity": "medium", "urgency": "scheduled",
            "affected_layer": "Optical",
            "applicable_roles": ("ROADM",),
            "applicable_vendors": ("nokia_sros",),
            "primary_alarm": {"type": "wavelength_drift", "target": "primary",
                              "primacy": 20, "detection": "drift_slope_exceeds_threshold"},
            "cascade": ({"delay_ms": 7200000, "alarm": "optical_signal_loss", "target": "primary",
                        "primacy": 90, "conditional": "drift_continues_until_channel_loss"},),
            "recovery_cascade": ({"delay_ms": 0, "alarm": "wavelength_locked", "target": "primary", "primacy": 5},),
            "snmp_oids": ({"vendor": "nokia_sros", "oid": "1.3.6.1.4.1.6527.6.1.7",
                            "varbinds": {"channelId": "<CHANNEL>", "driftGhz": "<DRIFT>"}},),
            "syslog_templates": {
                "nokia_sros": "OPTICAL-4-tmnxWavelengthDrift [Channel {channel}]: Wavelength drift {drift_ghz} GHz from expected",
            },
            "gnmi_paths": ("/terminal-device/logical-channels/channel[index={channel}]/state/frequency",),
            "intent_for_resolution": "manual_escalation",
            "agent_fixable": "predictive", "duration_model": "cascading",
            "specification_refs": ("ITU-T G.694.1",),
            "description": "DWDM wavelength drifting from grid centre. Bit error rate slowly increasing. Predictable failure — laser retune or replacement before signal lost.",
        },
    ]


__all__ = ["configuration_faults", "five_g_core_faults", "optical_faults"]
