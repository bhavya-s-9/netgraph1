"""Async Neo4j client for the Twin process.

Per `docs_netgraph/04-data_model.md` Neo4j schema + Iter 4 decision #1
(real Neo4j only — no in-memory fallback). Uses
`neo4j.AsyncGraphDatabase` so every query is awaitable; the FastAPI
event-loop never blocks on Bolt I/O.

All queries are tenant-scoped per `04-tenant_propagation.md`.
"""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass
from typing import Any, Literal

from neo4j import AsyncGraphDatabase
from neo4j.exceptions import Neo4jError

from src.common.config import settings
from src.common.logging import logger

# Routing-mode selector for path queries (Decision 2, 2026-06-01).
#
# - "isis"     : default. Path weighted by `isis_metric`; no edge filter.
# - "sr_policy": only traverse edges marked with a non-null `sr_policy_id`.
#                Models "follow the SR-imposed path" — the headend/endpoint
#                steer through the policy's segment list. Weight still
#                `isis_metric` (segments do not carry an independent metric
#                in v1).
# - "flex_algo": only traverse edges on the requested FlexAlgo plane.
#                Weight defaults to `isis_metric`; future plane-specific
#                weights (e.g. `latency_ms` for plane 129) can swap in.
#
# Both `shortest_path` and `alternate_paths` accept the same enum.
RoutingMode = Literal["isis", "sr_policy", "flex_algo"]

# Mapping table: routing_mode → (weight_field, edge_predicate_clause).
# edge_predicate_clause is appended to the WHERE clause of every path
# query so non-matching edges are dropped at planner time.
_ROUTING_MODE_MAP: dict[str, tuple[str, str]] = {
    "isis": (
        "isis_metric",
        "all(rel IN relationships(p) WHERE rel.isis_metric IS NOT NULL)",
    ),
    "sr_policy": (
        "isis_metric",
        "all(rel IN relationships(p) WHERE rel.sr_policy_id IS NOT NULL)",
    ),
    "flex_algo": (
        "isis_metric",
        # `$flex_algo_id` parameter must be passed by the caller. Default
        # plane (128) is the legal fallback when none is requested.
        "all(rel IN relationships(p) WHERE rel.flex_algo_id = $flex_algo_id)",
    ),
}


def _resolve_routing_mode(
    routing_mode: RoutingMode | None,
    weight_field: str | None,
) -> tuple[str, str]:
    """Resolve (weight_field, predicate_clause) from the routing-mode knob.

    Back-compat: callers passing `weight_field` directly still work — that
    path takes precedence and returns a generic non-null filter.
    """
    if weight_field is not None and routing_mode is None:
        return (
            weight_field,
            f"all(rel IN relationships(p) WHERE rel.{weight_field} IS NOT NULL)",
        )
    mode = routing_mode or "isis"
    if mode not in _ROUTING_MODE_MAP:
        raise ValueError(
            f"unknown routing_mode {mode!r}; valid: {sorted(_ROUTING_MODE_MAP)}"
        )
    return _ROUTING_MODE_MAP[mode]


@dataclass(slots=True)
class Neo4jHealth:
    reachable: bool
    device_count: int
    error: str | None = None


def _jsonable(value: Any) -> Any:
    """Convert neo4j temporal / spatial types to JSON-safe primitives.

    The link-metrics refresh job sets `r.metrics_refreshed_at = datetime()`,
    which surfaces as a `neo4j.time.DateTime` on read. Pydantic / FastAPI's
    default JSON encoder can't serialize it, so every device-detail
    response 500s. Walk dicts + lists and convert temporals to ISO strings.
    """
    # Local import — neo4j.time is only present once the driver is installed.
    from neo4j.time import Date, DateTime, Duration, Time

    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    if isinstance(value, (DateTime, Date, Time)):
        return value.iso_format()
    if isinstance(value, Duration):
        return value.iso_format()
    return value


class Neo4jStore:
    """Process-singleton Neo4j driver wrapper.

    Holds one `AsyncDriver`; FastAPI lifespan opens it on startup, closes
    on shutdown. Read methods accept `tenant_id` (defaults to
    `settings.default_tenant_id`).
    """

    def __init__(
        self,
        *,
        uri: str | None = None,
        username: str | None = None,
        password: str | None = None,
        database: str | None = None,
    ) -> None:
        self._uri = uri or settings.neo4j_uri
        self._user = username or settings.neo4j_username
        self._password = password or settings.neo4j_password
        self._database = database or settings.neo4j_database
        self._driver: Any = None  # AsyncDriver — typed via cast at use sites

    async def connect(self) -> None:
        if self._driver is not None:
            return
        self._driver = AsyncGraphDatabase.driver(
            self._uri,
            auth=(self._user, self._password),
        )
        # Verify connectivity early.
        await self._driver.verify_connectivity()
        logger.bind(process="twin").info(
            "neo4j connected", uri=self._uri, database=self._database,
        )

    async def aclose(self) -> None:
        if self._driver is not None:
            with contextlib.suppress(Exception):
                await self._driver.close()
            self._driver = None

    async def health(self) -> Neo4jHealth:
        try:
            if self._driver is None:
                await self.connect()
            assert self._driver is not None
            async with self._driver.session(database=self._database) as session:
                result = await session.run("MATCH (n:Device) RETURN count(n) AS c")
                record = await result.single()
                return Neo4jHealth(
                    reachable=True,
                    device_count=int(record["c"]) if record else 0,
                )
        except Exception as e:
            return Neo4jHealth(reachable=False, device_count=0, error=str(e))

    @contextlib.asynccontextmanager
    async def session(self) -> AsyncIterator[Any]:
        if self._driver is None:
            await self.connect()
        assert self._driver is not None
        async with self._driver.session(database=self._database) as s:
            yield s

    # ---- topology read helpers --------------------------------------

    async def get_device(
        self, hostname: str, *, tenant_id: str | None = None,
    ) -> dict[str, Any] | None:
        tid = tenant_id or settings.default_tenant_id
        async with self.session() as session:
            result = await session.run(
                """
                MATCH (d:Device {hostname: $h, tenant_id: $t})
                OPTIONAL MATCH (d)-[:LOCATED_AT]->(s:Site)
                RETURN d, s
                """,
                h=hostname, t=tid,
            )
            record = await result.single()
            if record is None:
                return None
            device = dict(record["d"])
            site = record["s"]
            if site is not None:
                device["site_detail"] = dict(site)
            return _jsonable(device)

    async def list_devices(
        self,
        *,
        role: str | None = None,
        site: str | None = None,
        vendor: str | None = None,
        tenant_id: str | None = None,
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        tid = tenant_id or settings.default_tenant_id
        clauses = ["d.tenant_id = $t"]
        params: dict[str, Any] = {"t": tid, "limit": limit}
        if role is not None:
            clauses.append("d.role = $role")
            params["role"] = role
        if site is not None:
            clauses.append("d.site = $site")
            params["site"] = site
        if vendor is not None:
            clauses.append("d.vendor = $vendor")
            params["vendor"] = vendor
        where = " AND ".join(clauses)
        async with self.session() as session:
            result = await session.run(
                f"MATCH (d:Device) WHERE {where} RETURN d LIMIT $limit",
                **params,
            )
            return [dict(r["d"]) async for r in result]

    async def neighbours(
        self,
        hostname: str,
        *,
        depth: int = 1,
        tenant_id: str | None = None,
    ) -> list[dict[str, Any]]:
        tid = tenant_id or settings.default_tenant_id
        depth = max(1, min(depth, 5))   # clamp for safety
        async with self.session() as session:
            result = await session.run(
                f"""
                MATCH (d:Device {{hostname: $h, tenant_id: $t}})
                MATCH path = (d)-[:CONNECTED_TO*1..{depth}]-(n:Device)
                WHERE n.tenant_id = $t
                WITH n, min(length(path)) AS hops
                RETURN n, hops ORDER BY hops, n.hostname
                """,
                h=hostname, t=tid,
            )
            return [
                {**dict(r["n"]), "hops": int(r["hops"])} async for r in result
            ]

    async def links_of(
        self,
        hostname: str,
        *,
        tenant_id: str | None = None,
    ) -> list[dict[str, Any]]:
        tid = tenant_id or settings.default_tenant_id
        async with self.session() as session:
            result = await session.run(
                """
                MATCH (d:Device {hostname: $h, tenant_id: $t})-[r:CONNECTED_TO]-(p:Device)
                RETURN r, p, startNode(r).hostname AS source
                """,
                h=hostname, t=tid,
            )
            out: list[dict[str, Any]] = []
            seen: set[tuple[str, str]] = set()
            async for record in result:
                rel = dict(record["r"])
                peer = dict(record["p"])
                peer_h = peer["hostname"]
                key = (min(hostname, peer_h), max(hostname, peer_h))
                if key in seen:
                    continue
                seen.add(key)
                rel["peer"] = peer_h
                rel["source"] = record["source"]
                out.append(_jsonable(rel))
            return out

    async def list_all_links(
        self,
        *,
        link_type: str | None = None,
        site: str | None = None,
        region: str | None = None,
        flex_algo_id: int | None = None,
        sr_policy_id: str | None = None,
        oper_status: str | None = None,
        limit: int = 5000,
        offset: int = 0,
        tenant_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Iter 10 backlog — aggregate links across the whole topology.

        Replaces the Map tab's per-device fan-out (1 RTT per device) with
        a single tenant-scoped scan + edge dedup. Each edge appears once
        (lex-smaller endpoint first) regardless of MATCH traversal
        direction. Optional filters narrow on link_type / site / region
        / flex_algo plane / SR policy id / oper_status.
        """
        tid = tenant_id or settings.default_tenant_id
        # Canonical-direction match: pick the lex-smaller hostname as the
        # `a` endpoint so each undirected edge yields a single row.
        clauses: list[str] = ["a.tenant_id = $t", "a.hostname < b.hostname"]
        params: dict[str, Any] = {"t": tid, "limit": int(limit), "offset": int(offset)}
        if link_type is not None:
            clauses.append("r.link_type = $link_type")
            params["link_type"] = link_type
        if site is not None:
            clauses.append("(a.site = $site OR b.site = $site)")
            params["site"] = site
        if region is not None:
            clauses.append("(a.region = $region OR b.region = $region)")
            params["region"] = region
        if flex_algo_id is not None:
            clauses.append("r.flex_algo_id = $flex_algo_id")
            params["flex_algo_id"] = int(flex_algo_id)
        if sr_policy_id is not None:
            clauses.append("r.sr_policy_id = $sr_policy_id")
            params["sr_policy_id"] = sr_policy_id
        if oper_status is not None:
            clauses.append("r.oper_status = $oper_status")
            params["oper_status"] = oper_status
        where = " AND ".join(clauses)
        query = (
            "MATCH (a:Device)-[r:CONNECTED_TO]->(b:Device) "
            f"WHERE {where} "
            "RETURN a.hostname AS a, b.hostname AS b, "
            "a.site AS site_a, b.site AS site_b, "
            "a.region AS region_a, b.region AS region_b, "
            "r AS rel "
            "ORDER BY a.hostname, b.hostname "
            "SKIP $offset LIMIT $limit"
        )
        async with self.session() as session:
            result = await session.run(query, **params)
            out: list[dict[str, Any]] = []
            async for record in result:
                rel = dict(record["rel"])
                rel["device_a"] = record["a"]
                rel["device_b"] = record["b"]
                rel["site_a"] = record["site_a"]
                rel["site_b"] = record["site_b"]
                rel["region_a"] = record["region_a"]
                rel["region_b"] = record["region_b"]
                out.append(_jsonable(rel))
            return out

    async def count_all_links(
        self,
        *,
        link_type: str | None = None,
        site: str | None = None,
        region: str | None = None,
        flex_algo_id: int | None = None,
        sr_policy_id: str | None = None,
        oper_status: str | None = None,
        tenant_id: str | None = None,
    ) -> int:
        """Total edges matching the same filters as ``list_all_links``."""
        tid = tenant_id or settings.default_tenant_id
        clauses: list[str] = ["a.tenant_id = $t", "a.hostname < b.hostname"]
        params: dict[str, Any] = {"t": tid}
        if link_type is not None:
            clauses.append("r.link_type = $link_type")
            params["link_type"] = link_type
        if site is not None:
            clauses.append("(a.site = $site OR b.site = $site)")
            params["site"] = site
        if region is not None:
            clauses.append("(a.region = $region OR b.region = $region)")
            params["region"] = region
        if flex_algo_id is not None:
            clauses.append("r.flex_algo_id = $flex_algo_id")
            params["flex_algo_id"] = int(flex_algo_id)
        if sr_policy_id is not None:
            clauses.append("r.sr_policy_id = $sr_policy_id")
            params["sr_policy_id"] = sr_policy_id
        if oper_status is not None:
            clauses.append("r.oper_status = $oper_status")
            params["oper_status"] = oper_status
        where = " AND ".join(clauses)
        async with self.session() as session:
            result = await session.run(
                "MATCH (a:Device)-[r:CONNECTED_TO]->(b:Device) "
                f"WHERE {where} "
                "RETURN count(r) AS n",
                **params,
            )
            record = await result.single()
            return int(record["n"]) if record else 0

    async def get_site(
        self,
        site_id: str,
        *,
        tenant_id: str | None = None,
    ) -> dict[str, Any] | None:
        tid = tenant_id or settings.default_tenant_id
        async with self.session() as session:
            result = await session.run(
                """
                MATCH (s:Site {id: $id, tenant_id: $t})
                OPTIONAL MATCH (d:Device {site: $id, tenant_id: $t})
                WITH s, count(d) AS device_count
                RETURN s, device_count
                """,
                id=site_id, t=tid,
            )
            record = await result.single()
            if record is None:
                return None
            site = dict(record["s"])
            site["device_count"] = int(record["device_count"])
            return site

    async def list_sites(
        self, *, tenant_id: str | None = None,
    ) -> list[dict[str, Any]]:
        tid = tenant_id or settings.default_tenant_id
        async with self.session() as session:
            result = await session.run(
                "MATCH (s:Site {tenant_id: $t}) RETURN s ORDER BY s.id",
                t=tid,
            )
            return [dict(r["s"]) async for r in result]

    async def resolve_ip(
        self, ip: str, *, tenant_id: str | None = None,
    ) -> str | None:
        tid = tenant_id or settings.default_tenant_id
        async with self.session() as session:
            result = await session.run(
                """
                MATCH (d:Device {tenant_id: $t})
                WHERE d.management_ip = $ip
                   OR d.loopback_ip = $ip
                   OR d.loopback_ipv6 = $ip
                RETURN d.hostname AS hostname LIMIT 1
                """,
                ip=ip, t=tid,
            )
            record = await result.single()
            return record["hostname"] if record else None

    # ---- shortest paths --------------------------------------------

    async def shortest_path(
        self,
        src: str,
        dst: str,
        *,
        tenant_id: str | None = None,
        weight_field: str | None = None,
        routing_mode: RoutingMode | None = None,
        flex_algo_id: int = 128,
    ) -> list[str] | None:
        """Find an unweighted shortest path between `src` and `dst`.

        `routing_mode` (Decision 2, 2026-06-01) selects the edge predicate:
        - "isis"     : default — edges with non-null isis_metric
        - "sr_policy": only edges marked with a non-null sr_policy_id
        - "flex_algo": only edges on the requested FlexAlgo plane
                       (`flex_algo_id`, defaults to 128 = default plane)

        Back-compat: passing `weight_field` directly bypasses routing_mode
        and uses a generic non-null filter on that field. New callers should
        prefer `routing_mode`.
        """
        tid = tenant_id or settings.default_tenant_id
        _wf, predicate = _resolve_routing_mode(routing_mode, weight_field)
        params: dict[str, Any] = {"src": src, "dst": dst, "t": tid}
        if routing_mode == "flex_algo":
            params["flex_algo_id"] = flex_algo_id
        async with self.session() as session:
            result = await session.run(
                f"""
                MATCH (a:Device {{hostname: $src, tenant_id: $t}}),
                      (b:Device {{hostname: $dst, tenant_id: $t}})
                MATCH p = shortestPath((a)-[:CONNECTED_TO*..15]-(b))
                WHERE {predicate}
                RETURN [n IN nodes(p) | n.hostname] AS hops
                """,
                **params,
            )
            record = await result.single()
            if record is None:
                return None
            hops = record["hops"]
            return list(hops) if hops else None

    async def alternate_paths(
        self,
        src: str,
        dst: str,
        *,
        k: int = 3,
        tenant_id: str | None = None,
        routing_mode: RoutingMode | None = None,
        flex_algo_id: int = 128,
    ) -> list[list[str]]:
        """Find up to k node-disjoint paths via cypher allShortestPaths.

        `routing_mode` honours the same enum as `shortest_path`. Edges not
        matching the mode's predicate are dropped at planner time.
        """
        tid = tenant_id or settings.default_tenant_id
        _wf, predicate = _resolve_routing_mode(routing_mode, None)
        params: dict[str, Any] = {"src": src, "dst": dst, "t": tid, "k": k}
        if routing_mode == "flex_algo":
            params["flex_algo_id"] = flex_algo_id
        async with self.session() as session:
            result = await session.run(
                f"""
                MATCH (a:Device {{hostname: $src, tenant_id: $t}}),
                      (b:Device {{hostname: $dst, tenant_id: $t}})
                MATCH p = allShortestPaths((a)-[:CONNECTED_TO*..15]-(b))
                WHERE {predicate}
                RETURN [n IN nodes(p) | n.hostname] AS hops LIMIT $k
                """,
                **params,
            )
            return [list(r["hops"]) async for r in result]

    # ---- writes (Iter 4: real sync handler replaces the Iter-3 stub) ---

    async def set_device_property(
        self,
        hostname: str,
        property_name: str,
        value: Any,
        *,
        tenant_id: str | None = None,
    ) -> tuple[bool, Any]:
        """Returns (found, old_value). H27: old_value captured before SET."""
        tid = tenant_id or settings.default_tenant_id
        # property name must be a safe identifier (handled at the caller; we
        # don't accept arbitrary user input here).
        if not _safe_property(property_name):
            raise ValueError(f"unsafe property name: {property_name!r}")
        from datetime import UTC, datetime
        async with self.session() as session:
            result = await session.run(
                f"""
                MATCH (d:Device {{hostname: $h, tenant_id: $t}})
                WITH d, d.{property_name} AS old_value
                SET d.{property_name} = $v,
                    d.{property_name}_last_updated = $now
                RETURN d.hostname AS hostname, old_value
                """,
                h=hostname, t=tid, v=value,
                now=datetime.now(tz=UTC).isoformat(),
            )
            record = await result.single()
            if record is None:
                return False, None
            return True, record["old_value"]

    async def set_link_property(
        self,
        device_a: str,
        device_b: str,
        property_name: str,
        value: Any,
        *,
        tenant_id: str | None = None,
    ) -> bool:
        tid = tenant_id or settings.default_tenant_id
        if not _safe_property(property_name):
            raise ValueError(f"unsafe property name: {property_name!r}")
        async with self.session() as session:
            result = await session.run(
                f"""
                MATCH (a:Device {{hostname: $a, tenant_id: $t}})
                      -[r:CONNECTED_TO]-
                      (b:Device {{hostname: $b, tenant_id: $t}})
                SET r.{property_name} = $v
                RETURN count(r) AS n
                """,
                a=device_a, b=device_b, t=tid, v=value,
            )
            record = await result.single()
            return record is not None and int(record["n"]) > 0


# ---- helpers --------------------------------------------------------


_ALLOWED_PROPS = frozenset({
    "oper_status", "admin_status", "bgp_session_status",
    "isis_state", "ospf_state",
})


def _safe_property(name: str) -> bool:
    return name in _ALLOWED_PROPS


# Iterable kept exported for tests + future bulk helpers.
_ = Iterable


_STORE: Neo4jStore | None = None


def get_store() -> Neo4jStore:
    global _STORE
    if _STORE is None:
        _STORE = Neo4jStore()
    return _STORE


async def reset_store() -> None:
    global _STORE
    if _STORE is not None:
        await _STORE.aclose()
    _STORE = None


__all__ = [
    "Neo4jHealth",
    "Neo4jStore",
    "get_store",
    "reset_store",
]
