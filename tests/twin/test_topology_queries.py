"""Neo4j-backed topology query tests.

Run against the live Neo4j the user has running (already seeded by
Iter 1 with ~2 119 devices). Tests are read-only.
"""

from __future__ import annotations

import pytest

from src.twin.store import get_store


@pytest.mark.fast
async def test_neo4j_reachable(neo4j_available: bool) -> None:
    store = get_store()
    health = await store.health()
    assert health.reachable
    assert health.device_count > 1000


@pytest.mark.fast
async def test_list_devices_returns_realistic_fleet(neo4j_available: bool) -> None:
    store = get_store()
    devs = await store.list_devices(limit=10_000)
    assert len(devs) > 1000
    roles = {d["role"] for d in devs}
    assert {"P", "PE"}.intersection(roles)


@pytest.mark.fast
async def test_list_devices_role_filter(neo4j_available: bool) -> None:
    store = get_store()
    p_devices = await store.list_devices(role="P", limit=1000)
    assert all(d["role"] == "P" for d in p_devices)


@pytest.mark.fast
async def test_get_device_round_trip(neo4j_available: bool) -> None:
    store = get_store()
    any_device = (await store.list_devices(limit=1))[0]
    hostname = any_device["hostname"]
    detail = await store.get_device(hostname)
    assert detail is not None
    assert detail["hostname"] == hostname


@pytest.mark.fast
async def test_neighbours_returns_connected_devices(
    neo4j_available: bool,
) -> None:
    store = get_store()
    p_devices = await store.list_devices(role="P", limit=1)
    if not p_devices:
        pytest.skip("no P devices")
    host = p_devices[0]["hostname"]
    nb = await store.neighbours(host, depth=1)
    assert len(nb) > 0
    assert all("hops" in n for n in nb)


@pytest.mark.fast
async def test_list_sites_has_all_50(neo4j_available: bool) -> None:
    store = get_store()
    sites = await store.list_sites()
    assert len(sites) >= 50
    by_id = {s["id"] for s in sites}
    assert {"PAR", "LON", "FRA", "NYC", "TYO"}.issubset(by_id)


@pytest.mark.fast
async def test_resolve_ip_known_device(neo4j_available: bool) -> None:
    """resolve_ip should match SOME device whose IP equals the query.

    Note: management subnets reuse `172.16.x.x/30` across sites; multiple
    devices may legitimately share a management IP. The contract is "an IP
    on a known device" not "a unique IP", so we verify by re-reading the
    returned device and asserting its IP set contains the queried value.
    """
    store = get_store()
    p_devices = await store.list_devices(role="P", limit=1)
    if not p_devices:
        pytest.skip("no P devices")
    ip = p_devices[0].get("management_ip") or p_devices[0].get("loopback_ip")
    if not ip:
        pytest.skip("no management/loopback ip on first device")
    found = await store.resolve_ip(ip)
    assert found is not None
    detail = await store.get_device(found)
    assert detail is not None
    ips = {detail.get("management_ip"), detail.get("loopback_ip"),
           detail.get("loopback_ipv6")}
    assert ip in ips


@pytest.mark.fast
async def test_shortest_path_p_to_p(neo4j_available: bool) -> None:
    store = get_store()
    p_devices = await store.list_devices(role="P", limit=10)
    if len(p_devices) < 2:
        pytest.skip("need 2 P devices")
    a = p_devices[0]["hostname"]
    b = p_devices[-1]["hostname"]
    path = await store.shortest_path(a, b)
    assert path is not None
    assert path[0] == a
    assert path[-1] == b


@pytest.mark.fast
async def test_list_all_links_dedupes_undirected_edges(
    neo4j_available: bool,
) -> None:
    """Iter 10 backlog — aggregate links endpoint.

    Verifies (1) each row is canonical-direction (lex-smaller endpoint
    as `device_a`), (2) no DIRECTION-mirror duplicates exist, and
    (3) the count helper agrees on cardinality.

    Note on parallel links: the backbone partial mesh + 5G SBA mesh
    legitimately attach the same pair of devices over multiple
    physical interfaces (ECMP). Those are NOT duplicates — they're
    independent edges with distinct `local_interface` / `remote_interface`
    properties. The dedup key here is the full physical-edge identity.
    """
    store = get_store()
    items = await store.list_all_links(limit=20_000)
    assert items, "expected at least some links"
    # Each row must satisfy `device_a < device_b` (canonical direction).
    for row in items:
        assert row["device_a"] < row["device_b"], row
    # Dedup on full physical-edge identity, not endpoint pair (ECMP
    # parallel links between the same hosts are legitimate).
    seen = {
        (
            r["device_a"], r["device_b"],
            r.get("local_interface", ""), r.get("remote_interface", ""),
        )
        for r in items
    }
    assert len(seen) == len(items), (
        f"duplicate physical edges: {len(items) - len(seen)} rows collide"
    )
    # count_all_links should match the row total.
    total = await store.count_all_links()
    assert total == len(items)


@pytest.mark.fast
async def test_list_all_links_link_type_filter(neo4j_available: bool) -> None:
    store = get_store()
    backbone = await store.list_all_links(link_type="backbone", limit=10_000)
    if not backbone:
        pytest.skip("no backbone links in this topology")
    assert all(r.get("link_type") == "backbone" for r in backbone)


@pytest.mark.fast
async def test_list_all_links_site_filter_touches_site(
    neo4j_available: bool,
) -> None:
    """At least one endpoint of every returned edge must sit in the site."""
    store = get_store()
    paris = await store.list_all_links(site="PAR", limit=10_000)
    if not paris:
        pytest.skip("no PAR links")
    assert all(r["site_a"] == "PAR" or r["site_b"] == "PAR" for r in paris)
