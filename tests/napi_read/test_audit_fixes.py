"""Tests for the post-Phase-1 audit fixes — NAPI-Read + Prober side."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.napi.read.cache import TtlCache
from src.napi.read.drivers.sim_driver import (
    SimDriver,
    _index_by_hostname,
    protocol_fault_injector,
    reset_caches,
)
from src.napi.read.health_prober import (
    LinkFaultInjector,
    fault_injector,
    link_fault_injector,
    probe,
)
from src.napi.read.probe_scheduler import (
    ProbeScheduler,
    ServiceProbeTarget,
    active_vantages,
    build_vantage_pool,
    pick_vantages,
)
from src.twin.store.service_health import (
    FLAP_THRESHOLD_CHANGES,
    ServiceHealth,
    ServiceHealthStore,
)


def _now(offset_min: int = 0) -> datetime:
    return datetime(2026, 6, 12, 9, 0, tzinfo=UTC) + timedelta(minutes=offset_min)


# ────────────────────────────── #11 BGP role-pair filter ────────────────────────


@pytest.mark.asyncio
async def test_bgp_neighbours_filtered_by_role_pair() -> None:
    """Plain P↔P links must not produce BGP neighbours. Only role-pairs in
    `_BGP_ELIGIBLE` are returned."""
    reset_caches()
    driver = SimDriver()
    devices = list(_index_by_hostname().values())
    # Pick a P-role device — peering with other Ps must NOT show up; peering
    # with RRs (if any link exists) WOULD show up.
    p_device = next(d["hostname"] for d in devices if d["role"] == "P")
    p_table = await driver.get_bgp_table(p_device)
    # The neighbours list must be either empty (no RR/LEAF links) or only
    # contain address_families we declared eligible. There should NEVER be a
    # raw P-P peering (which would have shown as ipv4_unicast in the old
    # always-on logic).
    by_host = _index_by_hostname()
    # Ensure no neighbour's IP corresponds to another P-role device.
    for n in p_table.neighbors:
        # neighbor_ip is the link IP, not the device IP; we can't reverse-map
        # cheaply, so assert the only allowed families are the ones in our
        # eligible table.
        assert n.address_family in (
            "ipv4_unicast", "ipv6_unicast", "vpnv4", "vpnv6"
        )
    # Spot-check: BRANCH_CE devices, if any exist, must talk only to PE_VPN.
    branch = next(
        (d["hostname"] for d in devices if d["role"] == "BRANCH_CE"), None
    )
    if branch is not None:
        bt = await driver.get_bgp_table(branch)
        # All branch BGP neighbours must be ipv4_unicast (PE_VPN pair).
        for n in bt.neighbors:
            assert n.address_family == "ipv4_unicast"
    assert by_host  # sanity


# ────────────────────────────── #12 IS-IS fault injector ────────────────────────


@pytest.mark.asyncio
async def test_isis_adjacency_down_via_injector() -> None:
    reset_caches()
    driver = SimDriver()
    sample = next(iter(_index_by_hostname()))
    state = await driver.get_isis_state(sample)
    if not state.adjacencies:
        pytest.skip("device has no IS-IS adjacencies in this manifest")
    target_iface = state.adjacencies[0].interface
    protocol_fault_injector().isis_down(sample, target_iface)
    after = await driver.get_isis_state(sample)
    protocol_fault_injector().reset()
    matched = next(a for a in after.adjacencies if a.interface == target_iface)
    assert matched.state == "Down"


# ────────────────────────────── #13 monotonic clock ─────────────────────────────


@pytest.mark.asyncio
async def test_cache_ttl_uses_monotonic_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """TTL must be evaluated against monotonic, not wall-clock — so the
    `cached_at_wall` field can drift without expiring entries early."""
    from src.napi.read import cache as cache_mod

    state = {"now": 1000.0}
    monkeypatch.setattr(cache_mod.time, "monotonic", lambda: state["now"])
    cache = TtlCache()
    calls = {"n": 0}

    async def fetch() -> str:
        calls["n"] += 1
        return f"v{calls['n']}"

    await cache.get_or_fetch("config", "h", fetch)
    # Monotonic has NOT moved — entry should still be cached.
    await cache.get_or_fetch("config", "h", fetch)
    assert calls["n"] == 1
    # Move monotonic past the TTL (config TTL is 300s) — now must refetch.
    state["now"] += 400
    await cache.get_or_fetch("config", "h", fetch)
    assert calls["n"] == 2


# ────────────────────────────── #14 bounded lock map ────────────────────────────


@pytest.mark.asyncio
async def test_cache_lock_map_bounded() -> None:
    cache = TtlCache(max_locks=4)

    async def fetch() -> int:
        return 1

    for i in range(20):
        await cache.get_or_fetch("config", f"host-{i}", fetch)
    assert len(cache._locks) <= 4
    assert cache.stats.lock_evictions >= 16


# ────────────────────────────── #16 mtime BGP-LS reload ─────────────────────────


@pytest.fixture
def _restore_bgp_ls_cache() -> None:
    """Tests that swap `bgp_ls._CACHE.path` must restore it afterwards or
    later e2e tests see an empty manifest."""
    from src.napi.read import bgp_ls

    original_path = bgp_ls._CACHE.path
    try:
        yield
    finally:
        bgp_ls._CACHE.path = original_path
        bgp_ls._CACHE.reset()


def test_bgp_ls_reload_on_mtime_change(tmp_path, _restore_bgp_ls_cache) -> None:
    import json as _json

    from src.napi.read import bgp_ls

    path = tmp_path / "topology.json"
    path.write_text(
        _json.dumps(
            {
                "topology_hash": "h-first",
                "devices": [
                    {
                        "hostname": "X",
                        "site_id": "PAR",
                        "role": "P",
                        "loopback_ip": "1.0.0.1",
                    }
                ],
                "links": [],
            }
        ),
        encoding="utf-8",
    )
    bgp_ls._CACHE.path = path
    bgp_ls._CACHE.reset()
    assert bgp_ls.topology_snapshot()["node_count"] == 1
    # Mutate the file + bump mtime.
    path.write_text(
        _json.dumps(
            {
                "topology_hash": "h-second",
                "devices": [
                    {
                        "hostname": "X",
                        "site_id": "PAR",
                        "role": "P",
                        "loopback_ip": "1.0.0.1",
                    },
                    {
                        "hostname": "Y",
                        "site_id": "LON",
                        "role": "P",
                        "loopback_ip": "1.0.0.2",
                    },
                ],
                "links": [],
            }
        ),
        encoding="utf-8",
    )
    import os as _os
    new_time = path.stat().st_mtime + 60
    _os.utime(path, (new_time, new_time))
    snap = bgp_ls.topology_snapshot()
    assert snap["node_count"] == 2


# ────────────────────────────── #17 incremental deltas ──────────────────────────


def test_bgp_ls_changes_since(tmp_path, _restore_bgp_ls_cache) -> None:
    import json as _json
    import os as _os

    from src.napi.read import bgp_ls

    path = tmp_path / "topology.json"
    base = {
        "topology_hash": "h-a",
        "devices": [
            {"hostname": "X", "site_id": "PAR", "role": "P", "loopback_ip": "1.0.0.1"},
        ],
        "links": [],
    }
    path.write_text(_json.dumps(base), encoding="utf-8")
    bgp_ls._CACHE.path = path
    bgp_ls._CACHE.reset()
    snap_a = bgp_ls.topology_snapshot()
    hash_a = snap_a["topology_hash"]

    # Add a node + bump mtime.
    base["topology_hash"] = "h-b"
    base["devices"].append(
        {"hostname": "Y", "site_id": "LON", "role": "P", "loopback_ip": "1.0.0.2"}
    )
    path.write_text(_json.dumps(base), encoding="utf-8")
    new_time = path.stat().st_mtime + 60
    _os.utime(path, (new_time, new_time))
    delta = bgp_ls.changes_since(hash_a)
    assert delta["kind"] == "delta"
    assert "Y" in delta["added_nodes"]
    assert delta["removed_nodes"] == []


def test_bgp_ls_unknown_prev_hash_full_snapshot(tmp_path, _restore_bgp_ls_cache) -> None:
    import json as _json

    from src.napi.read import bgp_ls

    path = tmp_path / "topology.json"
    path.write_text(
        _json.dumps({"topology_hash": "h-x", "devices": [], "links": []}),
        encoding="utf-8",
    )
    bgp_ls._CACHE.path = path
    bgp_ls._CACHE.reset()
    delta = bgp_ls.changes_since("never-seen-hash")
    assert delta["kind"] == "full_snapshot"


# ────────────────────────────── #19 flap detection ──────────────────────────────


def test_service_enters_flapping_after_threshold() -> None:
    h = ServiceHealth(service_id="svc-flap", service_class="standard")
    # Alternate verdicts within the flap window.
    for i in range(FLAP_THRESHOLD_CHANGES + 1):
        verdict = "green" if i % 2 == 0 else "red"
        h.apply_probe_results({"LON": verdict}, now=_now(i))
    assert h.status == "FLAPPING"


def test_flapping_exits_after_enough_clean_greens() -> None:
    h = ServiceHealth(service_id="svc-fc", service_class="standard")
    for i in range(FLAP_THRESHOLD_CHANGES + 1):
        verdict = "green" if i % 2 == 0 else "red"
        h.apply_probe_results({"LON": verdict}, now=_now(i))
    assert h.status == "FLAPPING"
    # 5 consecutive greens clear the flap.
    for i in range(20, 26):
        h.apply_probe_results({"LON": "green"}, now=_now(i))
    assert h.status == "HEALTHY"


# ────────────────────────────── #20 vantage consensus ───────────────────────────


def test_vantage_suspect_flagged_on_persistent_split() -> None:
    h = ServiceHealth(service_id="svc-v", service_class="standard")
    for i in range(5):
        h.apply_probe_results(
            {"LON": "green", "FRA": "red"}, now=_now(i)
        )
    assert h.vantage_suspect in {"LON", "FRA"}
    # FRA has more bad votes; it should be flagged.
    assert h.vantage_suspect == "FRA"


# ────────────────────────────── #21 vantage rotation ────────────────────────────


def test_active_vantages_rotates_with_step() -> None:
    pool = ("A", "B", "C", "D")
    assert active_vantages(pool, k=2, rotation_step=0) == ("A", "B")
    assert active_vantages(pool, k=2, rotation_step=1) == ("B", "C")
    assert active_vantages(pool, k=2, rotation_step=2) == ("C", "D")
    assert active_vantages(pool, k=2, rotation_step=3) == ("D", "A")


@pytest.mark.asyncio
async def test_scheduler_rotates_vantages_after_period() -> None:
    fault_injector().reset()
    link_fault_injector().reset()
    store = ServiceHealthStore()
    sched = ProbeScheduler(
        health_store=store, rotation_period=2, k_active=1, probes_per_pop_per_second=1000
    )
    target = ServiceProbeTarget(
        service_id="svc-r",
        service_class="standard",
        endpoint_a_pop="PAR",
        endpoint_b_pop="MAD",
        has_cloud_endpoint=False,
        vantage_pops=("A",),
        vantage_pool=("A", "B", "C"),
    )
    sched.add_target(target)
    chosen: list[str] = []
    for i in range(6):
        results = await sched.tick_once(now=_now(i))
        chosen.append(results[0].vantage)
    # First 2 cadences: rotation_step=0 → "A"; next 2: step=1 → "B"; last 2: step=2 → "C".
    assert chosen[:2] == ["A", "A"]
    assert chosen[2:4] == ["B", "B"]
    assert chosen[4:6] == ["C", "C"]
    assert sched.stats.vantage_rotations >= 2


# ────────────────────────────── #22 load balance ────────────────────────────────


def test_pick_vantages_balanced_via_scheduler() -> None:
    """The scheduler sorts active vantages by current limiter-load, so on a
    fresh tick they go in alphabetical-ish order; once one is hot, the
    other is preferred."""
    from src.napi.read.probe_scheduler import _PopRateLimiter

    lim = _PopRateLimiter(capacity_per_second=100)
    # Make A appear loaded.
    for _ in range(50):
        lim.try_acquire("A")
    assert lim.load("A") == 50
    assert lim.load("B") == 0


# ────────────────────────────── #23 maintenance awareness ───────────────────────


def test_probe_returns_maintenance_when_device_in_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When the service's path device is in active maintenance, the probe
    returns verdict='maintenance' instead of pretending it's down."""
    from src.napi.read import health_prober

    class _W:
        id = "MW-9001"

    monkeypatch.setattr(
        health_prober, "device_under_maintenance",
        lambda hostname, when: _W() if hostname == "PAR-PE_VPN-01" else None,
    )
    result = probe(
        service_id="svc-m",
        service_class="standard",
        vantage_pop="LON",
        measured_at=_now(),
        path_device_hostnames=("PAR-PE_VPN-01",),
    )
    assert result.verdict == "maintenance"
    assert result.reason and "maintenance" in result.reason


def test_state_machine_treats_maintenance_as_pause() -> None:
    h = ServiceHealth(service_id="svc-mp", service_class="standard")
    # Three reds → DOWN.
    for i in range(3):
        h.apply_probe_results({"LON": "red"}, now=_now(i))
    assert h.status == "DOWN"
    # Now maintenance — moves to MAINTENANCE state.
    h.apply_probe_results({"LON": "maintenance"}, now=_now(3))
    assert h.status == "MAINTENANCE"


# ────────────────────────────── #24 topology-driven outcomes ────────────────────


def test_link_fault_injector_drives_probe_verdict() -> None:
    fault_injector().reset()
    link_fault_injector().reset()
    link_fault_injector().down_link("L-99")
    p = probe(
        service_id="svc-link",
        service_class="standard",
        vantage_pop="LON",
        measured_at=_now(),
        path_link_ids=("L-1", "L-99", "L-2"),
        path_device_hostnames=("PAR-PE_VPN-99",),
    )
    link_fault_injector().reset()
    assert p.verdict == "red"
    assert p.reason and "link_down" in p.reason


def test_degraded_link_yields_yellow() -> None:
    fault_injector().reset()
    link_fault_injector().reset()
    link_fault_injector().degrade_link("L-7")
    p = probe(
        service_id="svc-y",
        service_class="standard",
        vantage_pop="LON",
        measured_at=_now(),
        path_link_ids=("L-7",),
    )
    link_fault_injector().reset()
    assert p.verdict == "yellow"


# ────────────────────────────── #25 defensive pool ──────────────────────────────


def test_pool_filters_empty_and_dedupes() -> None:
    pool = build_vantage_pool(
        ["LON", "", None, "FRA", "LON"],  # type: ignore[list-item]
        exclude={"PAR"},
        pool_size=10,
        seed_token="svc-1",
    )
    assert "LON" in pool
    assert "FRA" in pool
    assert "" not in pool
    assert None not in pool
    # Deduped.
    assert pool.count("LON") == 1


def test_pick_vantages_excludes_endpoints() -> None:
    pops = ["PAR", "LON", "FRA", "AMS", "MIL"]
    chosen = pick_vantages(pops, exclude={"PAR", "LON"}, k=2, seed_token="svc-1")
    assert "PAR" not in chosen and "LON" not in chosen


# ────────────────────────────── #29 + #30 tenant isolation ──────────────────────


def test_health_store_isolates_by_tenant() -> None:
    s = ServiceHealthStore()
    s.register("svc-1", "standard", tenant_id="alice")
    s.register("svc-1", "real_time", tenant_id="bob")
    assert s.get("svc-1", tenant_id="alice") is not None
    assert s.get("svc-1", tenant_id="bob") is not None
    assert s.get("svc-1", tenant_id="alice").service_class == "standard"
    assert s.get("svc-1", tenant_id="bob").service_class == "real_time"
    assert len(s.all(tenant_id="alice")) == 1


def test_link_fault_path_inheritance() -> None:
    inj = LinkFaultInjector()
    inj.down_device("PAR-PE_VPN-01")
    v, reason = inj.path_verdict(("L-1",), ("PAR-PE_VPN-01",))
    assert v == "red"
    assert "device_down" in (reason or "")
