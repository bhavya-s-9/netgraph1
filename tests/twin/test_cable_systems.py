"""Cable systems catalogue sanity tests."""

from __future__ import annotations

import pytest

from src.twin.store.cable_systems import (
    all_cables,
    cable_by_id,
    cables_between,
    cables_landing_at,
)


def test_cables_load() -> None:
    cables = all_cables()
    assert len(cables) >= 15


def test_marseille_is_subsea_hub() -> None:
    """Critique fix — MAR should land multiple major cables."""
    mar_cables = cables_landing_at("MAR")
    ids = {c.id for c in mar_cables}
    # Real OBS-relevant cables at Marseille.
    expected_subset = {"sea_me_we_4", "sea_me_we_5", "sea_me_we_6", "aae_1", "peace"}
    assert expected_subset.issubset(ids)


def test_dunant_endpoints() -> None:
    dunant = cable_by_id("dunant")
    assert "NYC" in dunant.endpoints
    assert "PAR" in dunant.endpoints


def test_cables_between() -> None:
    matches = cables_between("MAR", "SIN")
    assert len(matches) >= 3


def test_missing_cable_raises() -> None:
    with pytest.raises(KeyError):
        cable_by_id("imaginary_cable")


def test_cable_carriers_are_real() -> None:
    valid_carriers = {
        "orange", "telia", "lumen", "cogent", "ntt", "tata", "telxius", "sparkle",
        "zayo", "gcx", "hgc", "liquid_intelligent", "pccw_global",
        "verizon_partner_solutions",
    }
    for c in all_cables():
        for carrier in c.carriers:
            assert carrier in valid_carriers, f"unknown carrier on cable {c.id}: {carrier}"
