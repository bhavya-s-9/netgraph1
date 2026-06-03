"""Persist a generated Topology + BssBundle to Postgres + Neo4j.

Per `docs_netgraph/04-schema_addenda.md` "Topology persistence in Postgres"
and `04-data_model.md` Neo4j schema.

Sync model: bootstrap-only writes. Iter 1 calls this once at sim startup.
Iter 4 (Twin) is the live source of truth for state changes after that.

We use psycopg v3 + neo4j-python-driver here directly (not SQLAlchemy / ORMs)
since the writes are bulk and the schema is small.
"""

from __future__ import annotations

import json
from typing import Any

import psycopg
from neo4j import GraphDatabase

from src.common.config import settings
from src.sim.bss.generator import BssBundle
from src.sim.topology.builder import Topology
from src.sim.topology.cities import ALL_SITES
from src.sim.topology.ip_plan import IpBgpPlan


def _pg_dsn() -> str:
    """Convert SQLAlchemy DSN form back to plain libpq URL for psycopg."""
    dsn = settings.postgres_dsn
    if dsn.startswith("postgresql+psycopg://"):
        return dsn.replace("postgresql+psycopg://", "postgresql://", 1)
    return dsn


def _manifest_hash(topology: Topology) -> str:
    return topology.topology_hash()


def write_postgres(topology: Topology, plan: IpBgpPlan, bss: BssBundle) -> None:
    """Bulk-insert sites, devices, links, customers, services, topology_versions."""
    addr_by_host = plan.by_hostname
    with psycopg.connect(_pg_dsn()) as conn, conn.cursor() as cur:
        # Sites
        cur.executemany(
            """
            INSERT INTO sites (id, name, city, country, region, latitude,
                               longitude, weather_zone, coverage_class, tier, timezone)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                name = EXCLUDED.name, region = EXCLUDED.region
            """,
            [
                (s.id, s.city, s.city, s.country, s.region, s.lat, s.lon,
                 s.weather_zone, s.coverage_class, str(s.tier), s.timezone)
                for s in ALL_SITES
            ],
        )

        # Devices
        device_rows: list[tuple[Any, ...]] = []
        for d in topology.devices:
            a = addr_by_host.get(d.hostname)
            device_rows.append((
                d.hostname,
                d.site_id,
                d.region,
                d.vendor,
                d.role,
                d.os_version,
                a.mgmt_v4 if a else None,
                a.loopback_v4 if a else None,
                a.loopback_v6 if a else None,
                a.bgp_as if a else None,
                d.tier,
                d.seq_in_site,
                json.dumps({}),
            ))
        cur.executemany(
            """
            INSERT INTO devices (hostname, site, region, vendor, role, os_version,
                                 management_ip, loopback_ip, loopback_ipv6, bgp_as,
                                 tier, seq_in_site, metadata)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
            ON CONFLICT (hostname) DO NOTHING
            """,
            device_rows,
        )

        # Links (skip ip_a/ip_b until full link addressing wired)
        cur.execute("TRUNCATE links")
        cur.executemany(
            """
            INSERT INTO links (device_a, device_b, local_interface_a, local_interface_b,
                               link_type, bandwidth_gbps, isis_metric, ospf_cost, metadata)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
            ON CONFLICT DO NOTHING
            """,
            [
                (l.device_a, l.device_b, l.local_interface_a, l.local_interface_b,
                 l.link_type, l.bandwidth_gbps, l.isis_metric, l.ospf_cost,
                 json.dumps(l.metadata))
                for l in topology.links
            ],
        )

        # Customers
        cur.executemany(
            """
            INSERT INTO customers (id, name, region, country, language, sla_tier,
                                   contact_methods, contract_state, current_nps,
                                   contract_monthly_eur, metadata)
            VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s::jsonb)
            ON CONFLICT (id) DO NOTHING
            """,
            [
                (c.id, c.name, c.region, c.country, c.language, c.sla_tier,
                 json.dumps(list(c.contact_methods)), c.contract_state,
                 c.current_nps, c.contract_monthly_eur, json.dumps(c.metadata))
                for c in bss.customers
            ],
        )

        # Services
        cur.executemany(
            """
            INSERT INTO services (id, customer_id, service_type, primary_path, backup_path,
                                  sla_target_avail, sla_target_latency_ms, current_sla_state,
                                  bandwidth_gbps, ingress_device, egress_device, metadata)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
            ON CONFLICT (id) DO NOTHING
            """,
            [
                (s.id, s.customer_id, s.service_type,
                 list(s.primary_path), list(s.backup_path) if s.backup_path else None,
                 s.sla_target_avail, s.sla_target_latency_ms, s.current_sla_state,
                 s.bandwidth_gbps, s.ingress_device, s.egress_device, json.dumps(s.metadata))
                for s in bss.services
            ],
        )

        # topology_versions
        cur.execute(
            """
            INSERT INTO topology_versions (seed, profile, device_count, link_count,
                                           customer_count, service_count, manifest_hash)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (topology.seed, topology.profile, topology.device_count, topology.link_count,
             len(bss.customers), len(bss.services), _manifest_hash(topology)),
        )

        conn.commit()


def write_neo4j(topology: Topology, plan: IpBgpPlan) -> None:
    """Bulk-load devices + sites + CONNECTED_TO + LOCATED_AT into Neo4j."""
    addr_by_host = plan.by_hostname
    tenant = settings.default_tenant_id
    driver = GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_username, settings.neo4j_password),
    )
    try:
        with driver.session(database=settings.neo4j_database) as session:
            # Sites
            session.run("MATCH (n) DETACH DELETE n")  # bootstrap: clean slate
            session.execute_write(
                lambda tx: tx.run(
                    """
                    UNWIND $rows AS row
                    MERGE (s:Site {id: row.id})
                    SET s += row
                    """,
                    rows=[
                        {
                            "id": s.id,
                            "name": s.city,
                            "city": s.city,
                            "country": s.country,
                            "region": s.region,
                            "latitude": s.lat,
                            "longitude": s.lon,
                            "weather_zone": s.weather_zone,
                            "coverage_class": s.coverage_class,
                            "tier": str(s.tier),
                            "timezone": s.timezone,
                            "tenant_id": tenant,
                        }
                        for s in ALL_SITES
                    ],
                )
            )

            # Devices in batches of 500
            device_rows: list[dict[str, object]] = [
                {
                    "hostname": d.hostname,
                    "id": d.hostname,
                    "site": d.site_id,
                    "region": d.region,
                    "vendor": d.vendor,
                    "role": d.role,
                    "device_type": d.role,
                    "os_version": d.os_version,
                    "oper_status": "UP",
                    "admin_status": "UP",
                    "management_ip": addr_by_host[d.hostname].mgmt_v4
                        if d.hostname in addr_by_host else None,
                    "loopback_ip": addr_by_host[d.hostname].loopback_v4
                        if d.hostname in addr_by_host else None,
                    "loopback_ipv6": addr_by_host[d.hostname].loopback_v6
                        if d.hostname in addr_by_host else None,
                    "bgp_as": addr_by_host[d.hostname].bgp_as
                        if d.hostname in addr_by_host else None,
                    "tier": d.tier,
                    "tenant_id": tenant,
                }
                for d in topology.devices
            ]
            def _write_devices(tx: object, rows: list[dict[str, object]]) -> None:
                tx.run(  # type: ignore[attr-defined]
                    """
                    UNWIND $rows AS row
                    MERGE (d:Device {hostname: row.hostname})
                    SET d += row
                    WITH d, row
                    MATCH (s:Site {id: row.site})
                    MERGE (d)-[:LOCATED_AT]->(s)
                    """,
                    rows=rows,
                )

            for i in range(0, len(device_rows), 500):
                batch = device_rows[i:i + 500]
                session.execute_write(_write_devices, batch)

            # Links in batches. SR/FlexAlgo + latency fields per Iter 4
            # deep-gap A (2026-06-01) — backfilled by the SR overlay step in
            # `src/sim/topology/sr_overlay.py`. `flex_algo_id` defaults to
            # 128 (RFC 9350 §6 default plane) so older links without the
            # overlay still produce a valid integer.
            link_rows: list[dict[str, object]] = [
                {
                    "a": link.device_a,
                    "b": link.device_b,
                    "link_type": link.link_type,
                    "local_interface": link.local_interface_a,
                    "remote_interface": link.local_interface_b,
                    "bandwidth_gbps": link.bandwidth_gbps,
                    "isis_metric": link.isis_metric,
                    "ospf_cost": link.ospf_cost,
                    "latency_ms": link.latency_ms,
                    "sr_policy_id": link.sr_policy_id,
                    "flex_algo_id": link.flex_algo_id,
                    "oper_status": "UP",
                    "tenant_id": tenant,
                }
                for link in topology.links
            ]

            def _write_links(tx: object, rows: list[dict[str, object]]) -> None:
                tx.run(  # type: ignore[attr-defined]
                    """
                    UNWIND $rows AS row
                    MATCH (a:Device {hostname: row.a})
                    MATCH (b:Device {hostname: row.b})
                    MERGE (a)-[r:CONNECTED_TO {
                        link_type: row.link_type,
                        local_interface: row.local_interface,
                        remote_interface: row.remote_interface
                    }]->(b)
                    SET r.bandwidth_gbps = row.bandwidth_gbps,
                        r.isis_metric = row.isis_metric,
                        r.ospf_cost = row.ospf_cost,
                        r.latency_ms = row.latency_ms,
                        r.sr_policy_id = row.sr_policy_id,
                        r.flex_algo_id = row.flex_algo_id,
                        r.oper_status = row.oper_status,
                        r.tenant_id = row.tenant_id
                    """,
                    rows=rows,
                )

            for i in range(0, len(link_rows), 500):
                batch = link_rows[i:i + 500]
                session.execute_write(_write_links, batch)

            # SR policies + HAS_SEGMENT segment stack — Iter 4 deep-gap B
            # (2026-06-01). One SR_POLICY node per `topology.sr_policies`
            # entry, with an ordered `HAS_SEGMENT` relationship per
            # Node-SID in the policy's segment list. Per
            # migrations/neo4j/002_sr_flexalgo_and_latency.cypher.
            if topology.sr_policies:
                policy_rows: list[dict[str, object]] = [
                    {
                        "id": p.id,
                        "name": p.name,
                        "type": p.type,
                        "color": p.color,
                        "endpoint": p.endpoint,
                        "headend": p.headend,
                        "binding_sid": p.binding_sid,
                        "tenant_id": tenant,
                    }
                    for p in topology.sr_policies
                ]

                def _write_sr_policies(
                    tx: object, rows: list[dict[str, object]]
                ) -> None:
                    tx.run(  # type: ignore[attr-defined]
                        """
                        UNWIND $rows AS row
                        MERGE (p:SR_POLICY {id: row.id})
                        SET p.name = row.name,
                            p.type = row.type,
                            p.color = row.color,
                            p.endpoint = row.endpoint,
                            p.headend = row.headend,
                            p.binding_sid = row.binding_sid,
                            p.tenant_id = row.tenant_id,
                            p.created_at = datetime()
                        """,
                        rows=rows,
                    )

                for i in range(0, len(policy_rows), 500):
                    batch = policy_rows[i:i + 500]
                    session.execute_write(_write_sr_policies, batch)

                segment_rows: list[dict[str, object]] = []
                for p in topology.sr_policies:
                    for idx, (host, sid) in enumerate(p.segments):
                        segment_rows.append({
                            "policy_id": p.id,
                            "hostname": host,
                            "segment_index": idx,
                            "sid": sid,
                        })

                def _write_segments(
                    tx: object, rows: list[dict[str, object]]
                ) -> None:
                    tx.run(  # type: ignore[attr-defined]
                        """
                        UNWIND $rows AS row
                        MATCH (p:SR_POLICY {id: row.policy_id})
                        MATCH (d:Device {hostname: row.hostname})
                        MERGE (p)-[r:HAS_SEGMENT {segment_index: row.segment_index}]->(d)
                        SET r.sid = row.sid
                        """,
                        rows=rows,
                    )

                for i in range(0, len(segment_rows), 500):
                    batch = segment_rows[i:i + 500]
                    session.execute_write(_write_segments, batch)
    finally:
        driver.close()


def persist(topology: Topology, plan: IpBgpPlan, bss: BssBundle) -> None:
    """One-shot: write everything to both stores."""
    write_postgres(topology, plan, bss)
    write_neo4j(topology, plan)


__all__ = ["persist", "write_neo4j", "write_postgres"]
