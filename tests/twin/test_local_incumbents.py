"""Local-incumbent catalog tests."""

from __future__ import annotations

from src.twin.store.local_incumbents import (
    all_incumbents,
    dominant_provider,
    for_country,
)


def test_at_least_25_countries() -> None:
    assert len(all_incumbents()) >= 25


def test_india_jio_dominant() -> None:
    inc = for_country("IN")
    assert inc is not None
    assert inc.dominant == "jio"
    assert "airtel" in inc.providers


def test_uk_bt_dominant() -> None:
    inc = for_country("UK")
    assert inc is not None
    assert inc.dominant == "bt_openreach"


def test_germany_dt_dominant() -> None:
    assert dominant_provider("DE") == "deutsche_telekom"


def test_us_att_dominant() -> None:
    assert dominant_provider("US") == "at_t"


def test_japan_ntt_dominant() -> None:
    assert dominant_provider("JP") == "ntt_east_west"


def test_missing_country_returns_none() -> None:
    assert for_country("XX") is None
    assert dominant_provider("XX") is None


def test_dominant_is_in_providers() -> None:
    for inc in all_incumbents():
        assert inc.dominant in inc.providers
