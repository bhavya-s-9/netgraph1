"""Bundles + jurisdictions catalog sanity tests."""

from __future__ import annotations

import pytest

from src.twin.store.bundles import all_bundles, bundle_by_id, bundles_containing
from src.twin.store.jurisdictions import (
    all_jurisdictions,
    jurisdiction_by_id,
    jurisdictions_for_country,
)


def test_bundles_load() -> None:
    bundles = all_bundles()
    assert len(bundles) >= 4
    ids = {b.id for b in bundles}
    assert "business_booster" in ids


def test_bundle_by_id() -> None:
    b = bundle_by_id("business_booster")
    assert "sdwan_business" in b.contents
    assert b.discount_pct > 0


def test_bundle_missing_raises() -> None:
    with pytest.raises(KeyError):
        bundle_by_id("nope")


def test_bundles_containing_product() -> None:
    matches = bundles_containing("managed_firewall_paloalto")
    assert len(matches) >= 1
    assert all("managed_firewall_paloalto" in b.contents for b in matches)


def test_jurisdictions_load() -> None:
    juris = all_jurisdictions()
    assert len(juris) >= 15
    ids = {j.id for j in juris}
    assert "gdpr_eu" in ids
    assert "us_hipaa" in ids
    assert "china_pipl" in ids


def test_gdpr_excludes_us_clouds() -> None:
    gdpr = jurisdiction_by_id("gdpr_eu")
    excluded = " ".join(gdpr.excluded_cloud_zones)
    assert "aws_us" in excluded


def test_jurisdiction_by_country() -> None:
    de_jurs = jurisdictions_for_country("DE")
    ids = {j.id for j in de_jurs}
    assert "gdpr_eu" in ids
    assert "german_c5" in ids


def test_pci_dss_cross_jurisdictional() -> None:
    pci = jurisdiction_by_id("pci_dss")
    assert pci.countries == ()  # not country-bound
    assert len(pci.eligible_pops) == 56  # ALL → 56 sites
