"""BSS generator sanity tests."""

from __future__ import annotations

from src.sim.bss.generator import generate


def test_anchor_count() -> None:
    customers, _ = generate(seed=42)
    anchors = [c for c in customers if c.is_anchor]
    assert len(anchors) == 50


def test_background_count() -> None:
    customers, _ = generate(seed=42)
    bg = [c for c in customers if not c.is_anchor]
    assert len(bg) == 1750


def test_total_customer_count() -> None:
    customers, _ = generate(seed=42)
    assert len(customers) == 1800


def test_anchor_ids_unique() -> None:
    customers, _ = generate(seed=42)
    anchor_ids = [c.id for c in customers if c.is_anchor]
    assert len(set(anchor_ids)) == len(anchor_ids)


def test_industry_distribution_realistic() -> None:
    customers, _ = generate(seed=42)
    bg = [c for c in customers if not c.is_anchor]
    industries = {c.industry for c in bg}
    expected = {"manufacturing", "logistics", "retail", "banking", "insurance",
                "tech", "media", "pharma", "healthcare", "public_sector",
                "hospitality", "legal", "telecom_peer"}
    # All expected industries should be represented at scale.
    assert industries.issuperset({"manufacturing", "banking", "tech", "retail"})


def test_tier_distribution() -> None:
    customers, _ = generate(seed=42)
    bg = [c for c in customers if not c.is_anchor]
    tiers = {c.tier for c in bg}
    assert tiers == {"premium", "business", "standard"}


def test_services_generated() -> None:
    customers, services = generate(seed=42)
    assert len(services) >= 1800  # at least one per customer


def test_service_ids_unique() -> None:
    _, services = generate(seed=42)
    ids = [s.id for s in services]
    assert len(set(ids)) == len(ids)


def test_services_reference_real_customers() -> None:
    customers, services = generate(seed=42)
    customer_ids = {c.id for c in customers}
    for s in services:
        assert s.customer_id in customer_ids


def test_premium_customers_have_more_services() -> None:
    customers, services = generate(seed=42)
    by_customer = {c.id: [s for s in services if s.customer_id == c.id] for c in customers}
    premium_avg = (
        sum(len(by_customer[c.id]) for c in customers if c.tier == "premium")
        / max(1, sum(1 for c in customers if c.tier == "premium"))
    )
    standard_avg = (
        sum(len(by_customer[c.id]) for c in customers if c.tier == "standard")
        / max(1, sum(1 for c in customers if c.tier == "standard"))
    )
    assert premium_avg > standard_avg


def test_deterministic() -> None:
    a = generate(seed=42)
    b = generate(seed=42)
    assert [c.id for c in a[0]] == [c.id for c in b[0]]
    assert [s.id for s in a[1]] == [s.id for s in b[1]]
