"""Currency conversion + quote PDF rendering tests."""

from __future__ import annotations

from datetime import date, timedelta

from src.twin.quotes.currency import (
    TAX_PLACEHOLDER_PCT,
    apply_tax,
    convert_eur_to,
    rates,
)
from src.twin.quotes.pdf_generator import Quote, QuoteLineItem, render_quote_html, write_quote


def test_eur_identity() -> None:
    assert convert_eur_to(100.0, "EUR") == 100.0


def test_usd_conversion_positive() -> None:
    usd = convert_eur_to(100.0, "USD")
    assert usd > 90.0
    assert usd < 130.0


def test_jpy_conversion_larger_number() -> None:
    # JPY is a weak per-EUR unit → larger numeric value
    jpy = convert_eur_to(100.0, "JPY")
    assert jpy > 10_000


def test_tax_placeholder_is_five_percent() -> None:
    assert TAX_PLACEHOLDER_PCT == 5.0


def test_apply_tax() -> None:
    tax, total = apply_tax(100.0)
    assert abs(tax - 5.0) < 0.01
    assert abs(total - 105.0) < 0.01


def test_rates_load() -> None:
    r = rates()
    assert r.base == "EUR"
    assert "USD" in r.rates


def test_render_quote_html() -> None:
    quote = Quote(
        quote_id="Q-2026-0001",
        customer_id="cust-001",
        customer_name="Auralis Bank",
        customer_currency="EUR",
        issued_on=date(2026, 6, 9),
        valid_until=date(2026, 6, 9) + timedelta(days=30),
        line_items=(
            QuoteLineItem(
                description="Business VPN Premium 1Gbps PAR-FRA",
                capacity_tier="1gbps",
                monthly_eur=2800.0,
                one_time_eur=4000.0,
            ),
        ),
        feasibility_verdict="Feasible with diverse paths.",
        notes=("Synthetic pricing — v2 demo.",),
    )
    html = render_quote_html(quote)
    assert "Auralis Bank" in html
    assert "1gbps" in html
    assert "5%" in html  # tax placeholder line
    assert "DRAFT" in html
    assert "synthetic pricing" in html.lower()


def test_write_quote_creates_file(tmp_path: object) -> None:
    quote = Quote(
        quote_id="Q-test-write",
        customer_id="cust-001",
        customer_name="Test Customer",
        customer_currency="USD",
        issued_on=date(2026, 6, 9),
        valid_until=date(2026, 7, 9),
        line_items=(
            QuoteLineItem(description="Test", capacity_tier="1gbps",
                          monthly_eur=1000.0, one_time_eur=500.0),
        ),
        feasibility_verdict="Test verdict.",
    )
    path = write_quote(quote)
    assert path.exists()
    text = path.read_text(encoding="utf-8")
    assert "Test Customer" in text
