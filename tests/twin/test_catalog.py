"""Catalog reader sanity tests."""

from __future__ import annotations

import pytest

from src.twin.store.catalog import (
    all_carriers,
    all_products,
    carrier_by_id,
    product_by_id,
    products_at_pop,
)


def test_products_load() -> None:
    products = all_products()
    assert len(products) >= 14
    families = {p.family for p in products}
    expected = {"Flexible SD-WAN", "Business VPN", "Cloud Connect",
                "Managed Firewall VNE", "Transport Bandwidth", "Business Talk",
                "Business Ethernet DIA", "Business Ethernet DIA Premium",
                "Business Ethernet"}
    assert expected.issubset(families)


def test_ethernet_dia_product_kinds() -> None:
    products = all_products()
    dia = [p for p in products if p.kind == "dedicated_internet_access"]
    assert len(dia) >= 2
    for p in dia:
        assert p.extra.get("handoff") == "ethernet"


def test_business_ethernet_e_line_e_lan() -> None:
    products = all_products()
    eth = [p for p in products if p.kind == "carrier_ethernet"]
    types = {p.extra.get("service_type") for p in eth}
    assert "e_line" in types
    assert "e_lan" in types


def test_carriers_load() -> None:
    carriers = all_carriers()
    ids = {c.id for c in carriers}
    expected_core = {"orange", "telia", "lumen", "cogent", "ntt", "tata", "telxius", "sparkle"}
    expected_new = {"zayo", "gcx", "hgc", "liquid_intelligent", "pccw_global",
                    "verizon_partner_solutions"}
    assert expected_core.issubset(ids)
    assert expected_new.issubset(ids)


def test_carrier_transit_quality_classes() -> None:
    carriers = all_carriers()
    qualities = {c.transit_quality for c in carriers}
    assert {"premium", "standard", "commodity"}.issubset(qualities)


def test_cogent_is_commodity() -> None:
    from src.twin.store.catalog import carrier_by_id
    cogent = carrier_by_id("cogent")
    assert cogent.transit_quality == "commodity"


def test_product_by_id() -> None:
    p = product_by_id("sdwan_premium")
    assert p.family == "Flexible SD-WAN"
    assert "PAR" in p.pop_eligibility


def test_product_by_id_missing() -> None:
    with pytest.raises(KeyError):
        product_by_id("nope")


def test_carrier_by_id() -> None:
    c = carrier_by_id("orange")
    assert c.name == "Orange Backbone"
    assert "EMEA" in c.regions


def test_products_at_pop() -> None:
    par_products = products_at_pop("PAR")
    assert len(par_products) >= 8
    assert any(p.id == "cloud_connect_aws" for p in par_products)


def test_transport_available_at_every_pop() -> None:
    # transport_bandwidth uses 'ALL' eligibility — resolves to every site
    transport = product_by_id("transport_bandwidth")
    assert len(transport.pop_eligibility) == 56  # 12 + 44 = 56 sites


def test_prices_are_positive() -> None:
    for p in all_products():
        for opt in p.capacity_grid:
            assert opt.price_eur_month > 0
            assert opt.lead_days > 0
