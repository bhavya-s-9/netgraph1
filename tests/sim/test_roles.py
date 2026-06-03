"""Role policy structural tests."""

from __future__ import annotations

import pytest

from src.sim.topology.roles import (
    ALL_ROLES,
    DCFABRIC_POLICY,
    FIVEG_POLICY,
    TIER1_POLICY,
    TIER2_POLICY,
    VENDOR_PRNG_LABEL,
    policy_for_tier,
)


@pytest.mark.fast
def test_tier1_contains_p_and_rr() -> None:
    roles = {spec.role for spec in TIER1_POLICY}
    assert {"P", "RR", "ROADM"}.issubset(roles)


@pytest.mark.fast
def test_tier2_includes_fw_vnf() -> None:
    """FW_VNF included per Evolution-platform alignment (user choice 2026-05-28)."""
    roles = {spec.role for spec in TIER2_POLICY}
    assert "FW_VNF" in roles
    assert "PE" in roles
    assert "CE" in roles


@pytest.mark.fast
def test_5g_includes_all_nine_nfs() -> None:
    roles = {spec.role for spec in FIVEG_POLICY}
    assert roles == {"AMF", "SMF", "UPF", "NSSF", "AUSF", "UDM", "UDR", "PCF", "NRF"}


@pytest.mark.fast
def test_vendor_pools_non_empty() -> None:
    for spec in TIER1_POLICY + TIER2_POLICY + FIVEG_POLICY + DCFABRIC_POLICY:
        assert len(spec.vendors) > 0
        if spec.vendor_weights is not None:
            assert len(spec.vendor_weights) == len(spec.vendors)


@pytest.mark.fast
def test_policy_for_tier_dispatch() -> None:
    assert policy_for_tier(1) == TIER1_POLICY
    assert policy_for_tier(2) == TIER2_POLICY
    assert policy_for_tier("5g_core") == FIVEG_POLICY
    with pytest.raises(ValueError):
        policy_for_tier("bogus")


@pytest.mark.fast
def test_count_ranges_sensible() -> None:
    for spec in TIER1_POLICY + TIER2_POLICY + FIVEG_POLICY + DCFABRIC_POLICY:
        assert spec.count_min >= 0
        assert spec.count_max >= spec.count_min
        assert spec.count_max <= 50  # any role having more than 50 per site is a bug


@pytest.mark.fast
def test_dcfabric_contains_leaf_and_spine() -> None:
    """LEAF + SPINE added per ADR-0017 for DC fabric at VNF-hosting sites."""
    roles = {spec.role for spec in DCFABRIC_POLICY}
    assert roles == {"LEAF", "SPINE"}


@pytest.mark.fast
def test_vendor_prng_label_covers_all_six() -> None:
    assert set(VENDOR_PRNG_LABEL) == {
        "cisco_iosxe",
        "cisco_iosxr",
        "nokia_sros",
        "juniper_junos",
        "huawei_vrp",
        "ericsson",
    }


@pytest.mark.fast
def test_all_roles_includes_fw_vnf_and_sdwan() -> None:
    assert "FW_VNF" in ALL_ROLES
    assert "SDWAN_EDGE" in ALL_ROLES
    assert "SDWAN_HUB" in ALL_ROLES
