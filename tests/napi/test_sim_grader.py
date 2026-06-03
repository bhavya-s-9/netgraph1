"""Sim grader strictness tests.

Per Iter 5 decision #3: vendor grammar + intent sequence must match
exactly. Mutations applied on success; rejection on any mismatch.
"""

from __future__ import annotations

import os

import pytest

from src.sim.bootstrap import bootstrap_sim
from src.sim.device_registry import get_registry
from src.sim.internal_truth import reset_broadcaster
from src.sim.scenarios.engine import reset_engine
from src.sim.scenarios.grader import grade


@pytest.fixture(scope="module")
def booted() -> None:
    os.environ["SIM_AUTOSTART"] = "0"
    os.environ["SIM_EMITTER_ENABLED"] = "0"
    os.environ["SIM_SKIP_DB_WRITES"] = "1"
    reset_engine()
    reset_broadcaster()
    bootstrap_sim(write_to_dbs=False)


def _pick_device_with_vendor(vendor: str) -> str | None:
    for d in get_registry().all():
        if d.vendor == vendor and d.interfaces:
            return d.hostname
    return None


@pytest.mark.fast
def test_interface_reset_cisco_iosxe_valid(booted: None) -> None:
    host = _pick_device_with_vendor("cisco_iosxe")
    if not host:
        pytest.skip("no cisco_iosxe device")
    dev = get_registry().require(host)
    iface = next(iter(dev.interfaces))
    dev.interfaces[iface].oper_status = "DOWN"
    commands = [
        "configure terminal",
        f"interface {iface}",
        "shutdown",
        "no shutdown",
        "end",
    ]
    result = grade(
        device=host, vendor="cisco_iosxe", intent="interface_reset",
        commands=commands, apply_changes=True,
    )
    assert result.accepted is True
    assert result.graded == "VALID"
    assert dev.interfaces[iface].oper_status == "UP"


@pytest.mark.fast
def test_grader_rejects_wrong_vendor(booted: None) -> None:
    host = _pick_device_with_vendor("cisco_iosxe")
    if not host:
        pytest.skip("no cisco_iosxe device")
    result = grade(
        device=host, vendor="nokia_sros", intent="interface_reset",
        commands=["edit-config exclusive"],
    )
    assert result.accepted is False
    assert "vendor mismatch" in (result.reason or "").lower()


@pytest.mark.fast
def test_grader_rejects_malformed_command(booted: None) -> None:
    host = _pick_device_with_vendor("cisco_iosxe")
    if not host:
        pytest.skip("no cisco_iosxe device")
    iface = next(iter(get_registry().require(host).interfaces))
    result = grade(
        device=host, vendor="cisco_iosxe", intent="interface_reset",
        commands=[
            "configure terminal",
            f"interface {iface}",
            "this is not a valid command",
            "end",
        ],
    )
    assert result.accepted is False
    assert "vendor grammar" in (result.reason or "").lower()


@pytest.mark.fast
def test_grader_rejects_wrong_sequence(booted: None) -> None:
    host = _pick_device_with_vendor("cisco_iosxe")
    if not host:
        pytest.skip("no cisco_iosxe device")
    iface = next(iter(get_registry().require(host).interfaces))
    # interface_reset needs shutdown + no shutdown; only no shutdown given.
    result = grade(
        device=host, vendor="cisco_iosxe", intent="interface_reset",
        commands=[
            "configure terminal",
            f"interface {iface}",
            "no shutdown",
            "end",
        ],
    )
    assert result.accepted is False


@pytest.mark.fast
def test_grader_dry_run_does_not_apply(booted: None) -> None:
    host = _pick_device_with_vendor("cisco_iosxe")
    if not host:
        pytest.skip("no cisco_iosxe device")
    dev = get_registry().require(host)
    iface = next(iter(dev.interfaces))
    dev.interfaces[iface].oper_status = "DOWN"
    commands = [
        "configure terminal", f"interface {iface}",
        "shutdown", "no shutdown", "end",
    ]
    result = grade(
        device=host, vendor="cisco_iosxe", intent="interface_reset",
        commands=commands, apply_changes=False,
    )
    assert result.accepted is True
    # Dry-run must NOT flip the interface back up.
    assert dev.interfaces[iface].oper_status == "DOWN"
