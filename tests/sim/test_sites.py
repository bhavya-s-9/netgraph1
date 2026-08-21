"""Sanity tests for the v2 sites catalogue (post critique-driven overhaul)."""

from __future__ import annotations

import pytest

from src.sim.topology.sites import (
    ALL_SITES,
    SITE_COUNT_TIER1,
    SITE_COUNT_TIER2,
    SITE_COUNT_TOTAL,
    TIER1_SITES,
    TIER2_SITES,
    by_id,
    by_region,
    by_tier,
    sites_hash,
)


def test_counts() -> None:
    assert SITE_COUNT_TIER1 == 12
    assert SITE_COUNT_TIER2 == 44
    assert SITE_COUNT_TOTAL == 56


def test_all_ids_unique() -> None:
    ids = [s.id for s in ALL_SITES]
    assert len(ids) == len(set(ids))


def test_tier_separation() -> None:
    for s in TIER1_SITES:
        assert s.tier == 1
    for s in TIER2_SITES:
        assert s.tier == 2


def test_marseille_promoted_to_tier1() -> None:
    """Critique fix #1 — MAR is the single most important EMEA-Africa/APAC cable hub."""
    tier1_ids = {s.id for s in TIER1_SITES}
    assert "MAR" in tier1_ids


def test_hkg_promoted_to_tier1() -> None:
    """Critique fix — HKG is historically a hub site with multi-cable landings."""
    tier1_ids = {s.id for s in TIER1_SITES}
    assert "HKG" in tier1_ids


def test_lax_added_to_tier1() -> None:
    """Critique fix — trans-Pacific cable hub."""
    tier1_ids = {s.id for s in TIER1_SITES}
    assert "LAX" in tier1_ids


def test_stockholm_demoted() -> None:
    """Critique fix — STO is not OBS Tier-1 (Telia-owned Nordics)."""
    tier1_ids = {s.id for s in TIER1_SITES}
    assert "STO" not in tier1_ids
    tier2_ids = {s.id for s in TIER2_SITES}
    assert "STO" in tier2_ids


def test_new_emea_pops_present() -> None:
    """Critique fix — Lyon, Helsinki, Casablanca, Lagos, Nairobi, Riyadh, Tel Aviv, Doha."""
    tier2_ids = {s.id for s in TIER2_SITES}
    expected = {"LYS", "HEL", "CMN", "LOS", "NBO", "RUH", "TLV", "DOH"}
    assert expected.issubset(tier2_ids)


def test_bangalore_sydney_added() -> None:
    tier2_ids = {s.id for s in TIER2_SITES}
    assert "BLR" in tier2_ids
    assert "SYD" in tier2_ids


def test_latam_expanded() -> None:
    tier2_ids = {s.id for s in TIER2_SITES}
    expected = {"BOG", "MEX", "EZE", "SAO"}
    assert expected.issubset(tier2_ids)


def test_no_5g_sites_remain() -> None:
    for s in ALL_SITES:
        assert not s.id.startswith("5G-")


def test_by_id_lookup() -> None:
    mar = by_id("MAR")
    assert mar.city == "Marseille"
    assert mar.country == "FR"
    assert mar.tier == 1


def test_by_id_missing_raises() -> None:
    with pytest.raises(KeyError):
        by_id("NOPE")


def test_by_region_emea_is_majority() -> None:
    emea = by_region("EMEA")
    americas = by_region("Americas")
    apac = by_region("APAC")
    assert len(emea) + len(americas) + len(apac) == SITE_COUNT_TOTAL
    assert len(emea) > len(americas)
    assert len(emea) > len(apac)


def test_sites_hash_stable() -> None:
    h1 = sites_hash()
    h2 = sites_hash()
    assert h1 == h2
    assert len(h1) == 64


def test_lat_lon_valid() -> None:
    for s in ALL_SITES:
        assert -90.0 <= s.lat <= 90.0
        assert -180.0 <= s.lon <= 180.0
