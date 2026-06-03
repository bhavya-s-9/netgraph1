"""Site-catalogue determinism + structural sanity."""

from __future__ import annotations

import pytest

from src.sim.topology.cities import (
    ALL_SITES,
    FIVEG_CORE_SITES,
    SITE_COUNT_5G,
    SITE_COUNT_TIER1,
    SITE_COUNT_TIER2,
    SITE_COUNT_TOTAL,
    by_id,
    by_region,
    by_tier,
    sites_hash,
)


@pytest.mark.fast
def test_total_50_sites() -> None:
    assert SITE_COUNT_TIER1 == 10
    assert SITE_COUNT_TIER2 == 32
    assert SITE_COUNT_5G == 8
    assert SITE_COUNT_TOTAL == 50


@pytest.mark.fast
def test_sites_hash_stable() -> None:
    assert sites_hash() == sites_hash()
    assert len(sites_hash()) == 64


@pytest.mark.fast
def test_unique_ids() -> None:
    ids = [s.id for s in ALL_SITES]
    assert len(ids) == len(set(ids))


@pytest.mark.fast
def test_lookup() -> None:
    par = by_id("PAR")
    assert par.city == "Paris"
    assert par.tier == 1
    with pytest.raises(KeyError):
        by_id("XYZ")


@pytest.mark.fast
def test_region_distribution() -> None:
    emea = by_region("EMEA")
    apac = by_region("APAC")
    americas = by_region("Americas")
    assert len(emea) + len(apac) + len(americas) == SITE_COUNT_TOTAL
    # docs_netgraph/01-sites_full_list.md: EMEA dominant.
    assert len(emea) > len(apac) and len(emea) > len(americas)


@pytest.mark.fast
def test_5g_sites_colocated_with_real_site() -> None:
    for s in FIVEG_CORE_SITES:
        assert s.co_located_with is not None
        assert by_id(s.co_located_with).tier in (1, 2)


@pytest.mark.fast
def test_lat_lon_in_range() -> None:
    for s in ALL_SITES:
        assert -90.0 <= s.lat <= 90.0
        assert -180.0 <= s.lon <= 180.0


@pytest.mark.fast
def test_tier_filter() -> None:
    assert len(by_tier(1)) == SITE_COUNT_TIER1
    assert len(by_tier(2)) == SITE_COUNT_TIER2
    assert len(by_tier("5g_core")) == SITE_COUNT_5G


@pytest.mark.fast
def test_timezone_present() -> None:
    for s in ALL_SITES:
        assert "/" in s.timezone or s.timezone == "UTC"
