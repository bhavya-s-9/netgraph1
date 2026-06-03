"""Great-circle + nearest-K behaviour."""

from __future__ import annotations

import pytest

from src.sim.topology.cities import TIER1_SITES, by_id
from src.sim.topology.geo import great_circle_km, nearest_k


@pytest.mark.fast
def test_great_circle_zero_distance() -> None:
    assert great_circle_km(0, 0, 0, 0) == pytest.approx(0.0, abs=1e-6)


@pytest.mark.fast
def test_great_circle_known_pair() -> None:
    # Paris ↔ London is ~344 km.
    par = by_id("PAR")
    lon = by_id("LON")
    d = great_circle_km(par.lat, par.lon, lon.lat, lon.lon)
    assert 320 < d < 380


@pytest.mark.fast
def test_great_circle_symmetric() -> None:
    par = by_id("PAR")
    nyc = by_id("NYC")
    a = great_circle_km(par.lat, par.lon, nyc.lat, nyc.lon)
    b = great_circle_km(nyc.lat, nyc.lon, par.lat, par.lon)
    assert a == pytest.approx(b, rel=1e-9)


@pytest.mark.fast
def test_nearest_k_excludes_self() -> None:
    par = by_id("PAR")
    near = nearest_k(par.lat, par.lon, TIER1_SITES, k=3, exclude=par)
    ids = [s.id for s in near]
    assert "PAR" not in ids
    assert len(ids) == 3
    # Geographically closest Tier-1 site to Paris is London or Amsterdam.
    assert ids[0] in ("LON", "AMS", "FRA")


@pytest.mark.fast
def test_nearest_k_stable_under_ties() -> None:
    par = by_id("PAR")
    a = nearest_k(par.lat, par.lon, TIER1_SITES, k=3, exclude=par)
    b = nearest_k(par.lat, par.lon, TIER1_SITES, k=3, exclude=par)
    assert [s.id for s in a] == [s.id for s in b]
