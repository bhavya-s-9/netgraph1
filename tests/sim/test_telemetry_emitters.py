"""Integration tests for the syslog + SNMP emitters + gNMI provider.

Wire the scenario engine, inject `fiber_cut` on a real device from a
bootstrapped registry, then verify every transport produced a record.
"""

from __future__ import annotations

import os

import pytest

from src.sim.bootstrap import bootstrap_sim
from src.sim.device_registry import get_registry
from src.sim.internal_truth import reset_broadcaster
from src.sim.scenarios.engine import get_engine, reset_engine
from src.sim.telemetry.gnmi_provider import snapshot_device
from src.sim.telemetry.snmp_emitter import get_snmp_emitter, reset_snmp_emitter
from src.sim.telemetry.syslog_emitter import (
    get_syslog_emitter,
    reset_syslog_emitter,
)


@pytest.fixture(scope="module")
def booted() -> None:
    os.environ["SIM_AUTOSTART"] = "0"
    os.environ["SIM_EMITTER_ENABLED"] = "0"
    os.environ["SIM_SKIP_DB_WRITES"] = "1"
    reset_engine()
    reset_broadcaster()
    reset_syslog_emitter()
    reset_snmp_emitter()
    bootstrap_sim(write_to_dbs=False)


@pytest.mark.fast
async def test_fiber_cut_emits_on_all_transports(booted: None) -> None:
    registry = get_registry()
    # Pick the first P device with at least one interface.
    target = next(
        d for d in registry.all()
        if d.role == "P" and d.interfaces
    )
    iface = next(iter(target.interfaces))

    syslog = get_syslog_emitter()
    snmp = get_snmp_emitter()
    syslog.clear()
    snmp.clear()

    engine = get_engine()
    await engine.inject(
        fault_id="fiber_cut",
        target_hostname=target.hostname,
        target_interface=iface,
    )

    # Primary alarm fires synchronously; cascade may also schedule but the
    # primary is what we assert on.
    syslog_recs = syslog.tail(20)
    snmp_recs = snmp.tail(20)
    assert any(
        r.fault_id == "fiber_cut" and r.device == target.hostname
        for r in syslog_recs
    ), f"no syslog record for fiber_cut on {target.hostname}"
    assert any(
        r.fault_id == "fiber_cut" and r.source_hostname == target.hostname
        for r in snmp_recs
    ), f"no SNMP trap for fiber_cut on {target.hostname}"

    # gNMI provider must reflect the interface state change.
    updates = snapshot_device(target.hostname)
    oper_for_iface = [
        u for u in updates
        if u.path == f"/interfaces/interface[name={iface}]/state/oper-status"
    ]
    assert oper_for_iface, "no oper-status update produced"
    assert oper_for_iface[0].value == "DOWN"

    await engine.clear(target_hostname=target.hostname)


@pytest.mark.fast
async def test_ericsson_skips_syslog(booted: None) -> None:
    """ADR-0018 telemetry-channel: Ericsson devices produce no syslog."""
    registry = get_registry()
    eric = next(
        (d for d in registry.all() if d.vendor == "ericsson"), None,
    )
    if eric is None:
        pytest.skip("no Ericsson NF in the bootstrapped fleet")

    syslog = get_syslog_emitter()
    syslog.clear()

    engine = get_engine()
    await engine.inject(
        fault_id="amf_overload" if eric.role == "AMF" else "smf_session_failure",
        target_hostname=eric.hostname,
    )
    recs = [r for r in syslog.tail(20) if r.device == eric.hostname]
    assert not recs, f"ericsson device emitted syslog: {recs}"

    await engine.clear(target_hostname=eric.hostname)
