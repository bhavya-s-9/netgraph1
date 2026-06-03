"""Deterministic-PRNG contract tests."""

from __future__ import annotations

import pytest

from src.sim.topology.prng import PRNG


@pytest.mark.fast
def test_same_seed_same_stream_values() -> None:
    a = PRNG(1337).stream("sites")
    b = PRNG(1337).stream("sites")
    assert [a.random() for _ in range(20)] == [b.random() for _ in range(20)]


@pytest.mark.fast
def test_different_labels_diverge() -> None:
    p = PRNG(1337)
    s1 = p.stream("sites")
    s2 = p.stream("links.backbone")
    # Probability of full 20-value collision under independent seeds is < 2^-640.
    assert [s1.random() for _ in range(20)] != [s2.random() for _ in range(20)]


@pytest.mark.fast
def test_unregistered_label_rejected() -> None:
    with pytest.raises(KeyError):
        PRNG(1337).stream("not.in.LABELS")


@pytest.mark.fast
def test_stream_cached_per_label() -> None:
    p = PRNG(1337)
    assert p.stream("customers.names") is p.stream("customers.names")
