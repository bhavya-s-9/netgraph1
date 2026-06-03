"""Device.public_view exposes SR / FlexAlgo state — Iter 5 deep-gap B.

The NAPI snapshot path pulls ``/sim/topology/device/{hostname}`` which
returns ``Device.public_view()``. To capture an SR rollback baseline,
that view must surface the operator-applied SR policies + FlexAlgo
plane memberships the grader stores in ``running_config``.

Exposing these fields does NOT cross the zero-cheat boundary (ADR-0019):
SR / FlexAlgo state is operator-applied config, not fault truth.
"""

from __future__ import annotations

import pytest

from src.sim.device_registry import Device


def _make_device(rc: dict) -> Device:
    return Device(
        hostname="PE-PAR-01",
        site_id="PAR",
        region="EU-WEST",
        vendor="cisco_iosxr",
        role="PE",
        os_version="7.10.2",
        tier="1",
        seq_in_site=1,
        loopback_v4="10.0.0.1",
        loopback_v6="2001:db8::1",
        mgmt_v4="10.255.0.1",
        bgp_as=65000,
        running_config=rc,
    )


@pytest.mark.fast
def test_public_view_includes_sr_policies_and_flex_algo() -> None:
    dev = _make_device({
        "sr_policies": {
            "SRP-001": {"state": "ACTIVE", "color": "101", "endpoint": "1.2.3.4"},
        },
        "flex_algo": {"129": {"state": "PARTICIPATING"}},
    })
    view = dev.public_view()
    assert view["sr_policies"] == {
        "SRP-001": {"state": "ACTIVE", "color": "101", "endpoint": "1.2.3.4"},
    }
    assert view["flex_algo"] == {"129": {"state": "PARTICIPATING"}}


@pytest.mark.fast
def test_public_view_defaults_to_empty_when_no_running_config() -> None:
    """A bootstrapped device (no NAPI activity) returns empty dicts so the
    snapshot path doesn't have to handle None."""
    dev = _make_device({})
    view = dev.public_view()
    assert view["sr_policies"] == {}
    assert view["flex_algo"] == {}


@pytest.mark.fast
def test_public_view_omits_fault_state() -> None:
    """Zero-cheat: even with SR fields added, no fault keys appear."""
    dev = _make_device({"sr_policies": {"SRP-007": {"state": "ACTIVE"}}})
    view = dev.public_view()
    forbidden = {"fault_id", "is_faulty", "active_fault", "fault_label",
                 "_Device__active_fault"}
    assert forbidden.isdisjoint(view.keys())
