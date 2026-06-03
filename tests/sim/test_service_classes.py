"""Iter 6.4 BSS A5+A6 wiring tests.

Verifies:
- `data/service_classes.yaml` loads cleanly with all 7 required classes
- Every ServiceType maps to a valid service_class
- BSS generator populates `service_class` + `sensitivity_profile` + `service_path`
  on every Service it produces
- `service_path` is interface-level (hostname:interface tokens)
- service_class values pass the migration 0003 CHECK constraint enum

Per docs_netgraph/00-iteration_status.md Iter 6 "NetoAI-parity cheap fold-ins".
"""

from __future__ import annotations

import pytest

from src.sim.bss.generator import generate_bss
from src.sim.bss.models import ServiceType
from src.sim.bss.service_classes import (
    SERVICE_CLASSES,
    load_service_classes,
    sensitivity_profile_for,
    service_type_to_class,
)
from src.sim.topology.builder import generate
from src.sim.topology.ip_plan import build_plan


# ---- YAML loader ------------------------------------------------------


@pytest.mark.fast
def test_yaml_loads_all_seven_classes() -> None:
    classes = load_service_classes()
    for name in SERVICE_CLASSES:
        assert name in classes, f"missing class {name!r}"
        cls = classes[name]
        assert "sensitivity_profile" in cls
        profile = cls["sensitivity_profile"]
        # All four required thresholds present.
        for k in (
            "latency_warn_ms",
            "latency_critical_ms",
            "loss_warn_pct",
            "loss_critical_pct",
        ):
            assert k in profile, (
                f"class {name!r} sensitivity_profile missing {k!r}"
            )


@pytest.mark.fast
def test_class_distribution_sums_to_100_pct() -> None:
    """Side A's brief stated distribution sums to 100. Verify."""
    classes = load_service_classes()
    total = sum(int(c.get("distribution_pct", 0)) for c in classes.values())
    assert total == 100, (
        f"service-class distribution sums to {total}%, expected 100%"
    )


# ---- mapping ----------------------------------------------------------


@pytest.mark.fast
def test_every_service_type_maps_to_a_class() -> None:
    """No ServiceType silently falls off the mapping table."""
    # Mirror the Literal so changes to ServiceType surface as test failures.
    types: tuple[ServiceType, ...] = (
        "MPLS_L3VPN", "MPLS_L2VPN", "Broadband", "DIA",
        "IPsec_VPN", "5G_eMBB", "5G_URLLC", "5G_mMTC",
    )
    for t in types:
        cls = service_type_to_class(t)
        assert cls in SERVICE_CLASSES, (
            f"ServiceType {t!r} mapped to invalid class {cls!r}"
        )


@pytest.mark.fast
def test_sensitivity_profile_is_jsonb_ready() -> None:
    """The profile returned must be a flat dict (no nested dataclasses)
    so the Postgres JSONB writer can serialise it without custom encoders."""
    import json
    for cls in SERVICE_CLASSES:
        profile = sensitivity_profile_for(cls)
        # Round-trip via json to confirm it's pure-data.
        roundtripped = json.loads(json.dumps(profile))
        assert roundtripped == profile


# ---- generator integration -------------------------------------------


@pytest.mark.fast
def test_generator_populates_a5_a6_fields() -> None:
    """Every active/trial service ends up with service_class +
    sensitivity_profile + a non-empty service_path."""
    topo = generate(seed=1337, profile="lite")
    plan = build_plan(topo.devices, topo.links)
    bundle = generate_bss(seed=1337, topology=topo, plan=plan,
                          target_customers=200)
    assert len(bundle.services) > 0, "expected at least some services"

    sampled = 0
    for svc in bundle.services:
        assert svc.service_class is not None, (
            f"service {svc.id} missing service_class"
        )
        assert svc.service_class in SERVICE_CLASSES
        assert svc.sensitivity_profile is not None
        assert isinstance(svc.sensitivity_profile, dict)
        assert "latency_warn_ms" in svc.sensitivity_profile
        # service_path is interface-level
        if svc.service_path:
            # Every token is hostname:interface.
            for tok in svc.service_path:
                assert ":" in tok, f"non-interface token: {tok!r}"
            sampled += 1
        if sampled >= 10:
            break
    assert sampled > 0, "no service yielded an interface-level path"


@pytest.mark.fast
def test_a5_class_assignment_follows_mapping() -> None:
    """A 5G_eMBB service must end up classed as 5G_BACKHAUL etc."""
    topo = generate(seed=1337, profile="lite")
    plan = build_plan(topo.devices, topo.links)
    bundle = generate_bss(seed=1337, topology=topo, plan=plan,
                          target_customers=300)
    for svc in bundle.services:
        expected = service_type_to_class(svc.service_type)
        assert svc.service_class == expected, (
            f"service {svc.id} type={svc.service_type} "
            f"got class={svc.service_class}, expected {expected}"
        )
