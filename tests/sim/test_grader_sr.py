"""Sim grader — Segment Routing intents.

Iter 5 deep-gap A (2026-06-01). Verifies the flexible anchor matcher
accepts NAPI-rendered SR templates and rejects sequences with missing
anchors. Per-vendor smoke tests for the four SR intents:

  - apply_sr_policy
  - remove_sr_policy
  - change_flex_algo_membership
  - re_signal_sr_path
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


def _pick(vendor: str) -> str | None:
    for d in get_registry().all():
        if d.vendor == vendor:
            return d.hostname
    return None


# ---------------------------------------------------------------------------
# cisco_iosxr — full NAPI-rendered apply_sr_policy template (3 SIDs + BSID).
# ---------------------------------------------------------------------------


@pytest.mark.fast
def test_apply_sr_policy_cisco_iosxr_valid(booted: None) -> None:
    host = _pick("cisco_iosxr")
    if not host:
        pytest.skip("no cisco_iosxr device in fleet")
    commands = [
        "configure",
        "segment-routing",
        "traffic-eng",
        "segment-list name SRP-001-SL",
        "index 1 mpls label 16001",
        "index 2 mpls label 16005",
        "index 3 mpls label 16002",
        "exit",
        "policy SRP-001",
        "color 101 end-point ipv4 1.2.3.4",
        "candidate-paths",
        "preference 100",
        "explicit segment-list SRP-001-SL",
        "exit",
        "exit",
        "binding-sid mpls 9001",
        "exit",
        "exit",
        "exit",
        "commit",
    ]
    result = grade(
        device=host, vendor="cisco_iosxr", intent="apply_sr_policy",
        commands=commands, apply_changes=True,
    )
    assert result.accepted is True, result.reason
    sr_book = get_registry().require(host).running_config.get("sr_policies", {})
    assert "SRP-001" in sr_book


@pytest.mark.fast
def test_apply_sr_policy_cisco_iosxr_rejects_missing_segment_list(booted: None) -> None:
    """No `index .. mpls label ..` lines → at_least_one anchor fails."""
    host = _pick("cisco_iosxr")
    if not host:
        pytest.skip("no cisco_iosxr device")
    commands = [
        "configure",
        "segment-routing",
        "segment-list name SRP-002-SL",
        "exit",
        "color 101 end-point ipv4 1.2.3.4",
        "explicit segment-list SRP-002-SL",
        "commit",
    ]
    result = grade(
        device=host, vendor="cisco_iosxr", intent="apply_sr_policy",
        commands=commands,
    )
    assert result.accepted is False
    assert "anchor" in (result.reason or "").lower()


@pytest.mark.fast
def test_remove_sr_policy_cisco_iosxr_valid(booted: None) -> None:
    host = _pick("cisco_iosxr")
    if not host:
        pytest.skip("no cisco_iosxr device")
    commands = [
        "configure",
        "no segment-routing traffic-eng policy SRP-XYZ",
        "commit",
    ]
    result = grade(
        device=host, vendor="cisco_iosxr", intent="remove_sr_policy",
        commands=commands,
    )
    assert result.accepted is True, result.reason


@pytest.mark.fast
def test_re_signal_sr_path_cisco_iosxr_valid(booted: None) -> None:
    host = _pick("cisco_iosxr")
    if not host:
        pytest.skip("no cisco_iosxr device")
    commands = ["clear segment-routing traffic-eng policy SRP-001 reoptimize"]
    result = grade(
        device=host, vendor="cisco_iosxr", intent="re_signal_sr_path",
        commands=commands,
    )
    assert result.accepted is True, result.reason


# ---------------------------------------------------------------------------
# nokia_sros — full apply_sr_policy template.
# ---------------------------------------------------------------------------


@pytest.mark.fast
def test_apply_sr_policy_nokia_sros_valid(booted: None) -> None:
    host = _pick("nokia_sros")
    if not host:
        pytest.skip("no nokia_sros device")
    commands = [
        "edit-config exclusive",
        '/configure router segment-routing segment-lists segment-list "SRP-NOK-1-SL"',
        "hop 1 mpls-label 16001",
        "hop 2 mpls-label 16002",
        "exit",
        '/configure router segment-routing sr-policies static policy "SRP-NOK-1"',
        "color 101 endpoint 1.2.3.4",
        'segment-list "SRP-NOK-1-SL" preference 100',
        "binding-sid 9002",
        "no shutdown",
        "commit",
        "quit",
    ]
    result = grade(
        device=host, vendor="nokia_sros", intent="apply_sr_policy",
        commands=commands, apply_changes=True,
    )
    assert result.accepted is True, result.reason


@pytest.mark.fast
def test_re_signal_sr_path_nokia_sros_valid(booted: None) -> None:
    host = _pick("nokia_sros")
    if not host:
        pytest.skip("no nokia_sros device")
    commands = ['/tools perform router mpls te re-signal lsp "SRP-NOK-1"']
    result = grade(
        device=host, vendor="nokia_sros", intent="re_signal_sr_path",
        commands=commands,
    )
    assert result.accepted is True, result.reason


# ---------------------------------------------------------------------------
# juniper_junos — full apply_sr_policy template.
# ---------------------------------------------------------------------------


@pytest.mark.fast
def test_apply_sr_policy_juniper_junos_valid(booted: None) -> None:
    host = _pick("juniper_junos")
    if not host:
        pytest.skip("no juniper_junos device")
    commands = [
        "configure exclusive",
        "set protocols source-packet-routing segment-list SRP-JUN-1-SL label 16001",
        "set protocols source-packet-routing segment-list SRP-JUN-1-SL label 16002",
        "set protocols source-packet-routing source-routing-path SRP-JUN-1 color 101",
        "set protocols source-packet-routing source-routing-path SRP-JUN-1 to ip 1.2.3.4",
        "set protocols source-packet-routing source-routing-path SRP-JUN-1 primary SRP-JUN-1-SL",
        "set protocols source-packet-routing source-routing-path SRP-JUN-1 binding-sid 9003",
        "commit",
        "exit",
    ]
    result = grade(
        device=host, vendor="juniper_junos", intent="apply_sr_policy",
        commands=commands, apply_changes=True,
    )
    assert result.accepted is True, result.reason


@pytest.mark.fast
def test_re_signal_sr_path_juniper_junos_valid(booted: None) -> None:
    host = _pick("juniper_junos")
    if not host:
        pytest.skip("no juniper_junos device")
    commands = ["clear path-computation-client lsp SRP-JUN-1"]
    result = grade(
        device=host, vendor="juniper_junos", intent="re_signal_sr_path",
        commands=commands,
    )
    assert result.accepted is True, result.reason


# ---------------------------------------------------------------------------
# Cross-vendor mismatch — commands meant for cisco shouldn't pass on nokia.
# ---------------------------------------------------------------------------


@pytest.mark.fast
def test_apply_sr_policy_vendor_mismatch(booted: None) -> None:
    """A device whose vendor is nokia_sros, called as cisco_iosxr →
    vendor-mismatch rejection (predates the SR pathway)."""
    host = _pick("nokia_sros")
    if not host:
        pytest.skip("no nokia_sros device")
    commands = ["configure", "segment-routing", "commit"]
    result = grade(
        device=host, vendor="cisco_iosxr", intent="apply_sr_policy",
        commands=commands,
    )
    assert result.accepted is False
    assert "vendor mismatch" in (result.reason or "").lower()
