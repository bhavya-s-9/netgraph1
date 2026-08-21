"""Branch site loader tests."""

from __future__ import annotations

from src.sim.bss.branch_sites import (
    all_branch_sites,
    branches_for_customer,
    total_branch_count,
)


def test_branches_load() -> None:
    assert len(all_branch_sites()) > 0


def test_auralis_has_eu_and_us_branches() -> None:
    """Auralis = 14 EU + 3 US sites per anchor profile."""
    branches = branches_for_customer("cust-001")
    eu_total = sum(b.count for b in branches if b.country in
                   {"FR", "DE", "UK", "IT", "NL"})
    us_total = sum(b.count for b in branches if b.country == "US")
    assert eu_total >= 14
    assert us_total >= 3


def test_metrocart_80_sites() -> None:
    branches = branches_for_customer("cust-002")
    total = sum(b.count for b in branches)
    assert total == 80


def test_branches_anchor_to_valid_pops() -> None:
    """Every branch's nearest_pop must be a real site."""
    from src.sim.topology.sites import ALL_SITES
    valid_pops = {s.id for s in ALL_SITES}
    for b in all_branch_sites():
        assert b.nearest_pop in valid_pops


def test_total_branch_count_realistic() -> None:
    n = total_branch_count()
    # 16 anchors with branches, ranging from a few to 80 each
    assert 200 <= n <= 500


def test_missing_customer_returns_empty() -> None:
    assert branches_for_customer("cust-bg-99999") == ()
