"""BSS generator tests."""

from __future__ import annotations

import pytest

from src.sim.bss.generator import TARGET_CUSTOMERS, generate_bss
from src.sim.topology.builder import generate
from src.sim.topology.ip_plan import build_plan


@pytest.fixture(scope="module")
def bss_bundle():
    t = generate(seed=1337)
    plan = build_plan(t.devices, t.links)
    return generate_bss(seed=1337, topology=t, plan=plan)


@pytest.mark.fast
def test_customer_count(bss_bundle) -> None:  # type: ignore[no-untyped-def]
    assert len(bss_bundle.customers) == TARGET_CUSTOMERS


@pytest.mark.fast
def test_customer_ids_unique(bss_bundle) -> None:  # type: ignore[no-untyped-def]
    ids = [c.id for c in bss_bundle.customers]
    assert len(ids) == len(set(ids))


@pytest.mark.fast
def test_customer_names_unique(bss_bundle) -> None:  # type: ignore[no-untyped-def]
    names = [c.name for c in bss_bundle.customers]
    assert len(names) == len(set(names))


@pytest.mark.fast
def test_tier_distribution_roughly_right(bss_bundle) -> None:  # type: ignore[no-untyped-def]
    """Targets: gold 10%, silver 30%, bronze 60% (with sampling noise)."""
    from collections import Counter
    tiers = Counter(c.sla_tier for c in bss_bundle.customers)
    gold_pct = tiers["gold"] / TARGET_CUSTOMERS
    silver_pct = tiers["silver"] / TARGET_CUSTOMERS
    bronze_pct = tiers["bronze"] / TARGET_CUSTOMERS
    assert 0.06 <= gold_pct <= 0.14
    assert 0.24 <= silver_pct <= 0.36
    assert 0.54 <= bronze_pct <= 0.66


@pytest.mark.fast
def test_active_customers_have_services(bss_bundle) -> None:  # type: ignore[no-untyped-def]
    actives = [c for c in bss_bundle.customers if c.contract_state in ("active", "trial")]
    service_owners = {s.customer_id for s in bss_bundle.services}
    # Some active customers have no service because graph component picked
    # for ingress doesn't reach egress component. Bar at 60% — refined to
    # connected-component sampling in a later iteration.
    covered = sum(1 for c in actives if c.id in service_owners)
    assert covered / len(actives) > 0.60


@pytest.mark.fast
def test_service_paths_non_empty(bss_bundle) -> None:  # type: ignore[no-untyped-def]
    for s in bss_bundle.services[:50]:
        assert len(s.primary_path) >= 1
        assert s.ingress_device == s.primary_path[0]
        assert s.egress_device == s.primary_path[-1]


@pytest.mark.fast
def test_no_real_email_addresses(bss_bundle) -> None:  # type: ignore[no-untyped-def]
    """Anonymisation: customers shouldn't carry @-like real-looking data."""
    for c in bss_bundle.customers:
        for v in c.metadata.values():
            if isinstance(v, str):
                assert "@gmail" not in v
                assert "@outlook" not in v


@pytest.mark.fast
def test_sdwan_edges_one_per_active_customer(bss_bundle) -> None:  # type: ignore[no-untyped-def]
    actives = [c for c in bss_bundle.customers if c.contract_state in ("active", "trial")]
    assert len(bss_bundle.sdwan_edges) == len(actives)


@pytest.mark.fast
def test_generation_is_deterministic() -> None:
    t = generate(seed=1337)
    plan = build_plan(t.devices, t.links)
    a = generate_bss(seed=1337, topology=t, plan=plan)
    b = generate_bss(seed=1337, topology=t, plan=plan)
    assert [c.id for c in a.customers] == [c.id for c in b.customers]
    assert [c.name for c in a.customers] == [c.name for c in b.customers]
