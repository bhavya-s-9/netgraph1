"""Multi-carrier service path + carrier-constraint tests."""

from __future__ import annotations

from src.sim.bss.generator import generate
from src.sim.bss.models import CarrierConstraint


def test_path_segments_synthesized_for_anchors() -> None:
    customers, services = generate(seed=42)
    anchor_ids = {c.id for c in customers if c.is_anchor}
    anchor_services = [s for s in services if s.customer_id in anchor_ids]
    # Most anchor services should have at least one path segment.
    with_segments = [s for s in anchor_services if len(s.path_segments) > 0]
    assert len(with_segments) / max(1, len(anchor_services)) > 0.8


def test_cross_country_service_has_multiple_carriers() -> None:
    """Cross-country service should show last-mile A + backbone + last-mile B."""
    _, services = generate(seed=42)
    cross_country = [
        s for s in services
        if s.endpoint_a_pop != s.endpoint_b_pop
        and len(s.path_segments) >= 3
    ]
    assert len(cross_country) > 0, "no cross-country multi-segment services found"
    # Sample one — should have local_loop_a, backbone/in_country_metro, local_loop_b
    sample = cross_country[0]
    kinds = [seg.kind for seg in sample.path_segments]
    assert "local_loop_a" in kinds
    assert "local_loop_b" in kinds


def test_indian_service_uses_indian_incumbent() -> None:
    """A service originating in India should have an Indian local incumbent on the first segment."""
    _, services = generate(seed=42)
    indian_services = [s for s in services if s.endpoint_a_pop in {"BOM", "DEL"}]
    if indian_services:
        sample = next(s for s in indian_services if s.path_segments)
        first_seg = sample.path_segments[0]
        assert first_seg.kind == "local_loop_a"
        # India local incumbents
        indian_providers = {"jio", "airtel", "tata_communications_in", "bsnl"}
        assert first_seg.carrier in indian_providers


def test_carrier_constraint_must_use_respected() -> None:
    """Auralis Bank (cust-001) must_use=[orange] — every backbone segment of
    every Auralis service should be orange."""
    _, services = generate(seed=42)
    auralis_services = [s for s in services if s.customer_id == "cust-001"]
    assert len(auralis_services) > 0
    for s in auralis_services:
        backbone_segs = [seg for seg in s.path_segments if seg.kind == "backbone"]
        for seg in backbone_segs:
            # Should be orange (or fall-back from must_use list).
            assert seg.carrier == "orange", (
                f"Auralis backbone segment used {seg.carrier}, expected orange"
            )


def test_carrier_constraint_must_avoid_respected() -> None:
    """O2-Telefonica peer (cust-004) must_avoid=[cogent] — never cogent on any segment."""
    _, services = generate(seed=42)
    o2_services = [s for s in services if s.customer_id == "cust-004"]
    for s in o2_services:
        for seg in s.path_segments:
            assert seg.carrier != "cogent", (
                f"O2 service hit cogent despite must_avoid"
            )


def test_carrier_constraints_persisted_on_service() -> None:
    """Anchor with constraints should carry the CarrierConstraint object."""
    _, services = generate(seed=42)
    auralis = next(s for s in services if s.customer_id == "cust-001")
    assert auralis.carrier_constraints.must_use == ("orange",)
    assert auralis.carrier_constraints.require_diversity is True


def test_no_constraints_for_background_customers() -> None:
    """Background customers default to empty CarrierConstraint."""
    customers, services = generate(seed=42)
    bg_customer = next(c for c in customers if not c.is_anchor)
    bg_services = [s for s in services if s.customer_id == bg_customer.id]
    if bg_services:
        assert bg_services[0].carrier_constraints == CarrierConstraint()
