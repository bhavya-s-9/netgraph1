"""Phase 0 bootstrap — generates the v2 synthesized world end-to-end and
loads it into the Neo4j + Postgres clients (in-memory + JSON-on-disk in v2).

Run: `python -m src.sim.bootstrap` from project root.

This is NOT safe to call concurrently from the same process — global
allocators (`reset_port_allocator`) get wiped, and in-flight reads of
those globals will race against the regen. The CLI entrypoint passes
`hard_reset=True`; library callers should leave it False to keep the
existing state additive.

Outputs:
  data/manifest/topology.json
  data/manifest/customers.json
  data/manifest/services.json
  data/manifest/summary.json
  data/manifest/historian/<link_id>.jsonl   (180-day counter history)
  data/manifest/postgres/{customers,services}.jsonl
  data/manifest/neo4j/{devices,links}.jsonl
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from src.sim.bss.branch_topology import integrate_branches_into_topology
from src.sim.bss.generator import generate as generate_bss
from src.sim.telemetry.historian_seed import seed_history
from src.sim.topology.builder import generate as generate_topology
from src.sim.topology.builder import reset_port_allocator
from src.sim.topology.manifest import topology_hash
from src.sim.topology.manifest import write as write_topology
from src.twin.store.neo4j_client import client as neo4j_client
from src.twin.store.postgres_client import client as pg_client
from src.twin.store.service_path import resolve_all_service_paths

ROOT = Path(__file__).resolve().parents[2]
MANIFEST_DIR = ROOT / "data" / "manifest"


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


def main(seed: int = 42, seed_history_days: int = 30,
         max_history_links: int | None = 100,
         hard_reset: bool = False) -> dict[str, object]:
    # `max_history_links=100` keeps first-run cheap (~2.6M samples).
    # For production-mode seeding (full ~3,870 links, ~100M samples), call
    # with `max_history_links=None` — runtime jumps to ~3-5 min on dev hardware.
    #
    # `hard_reset=True` wipes the process-global port allocator and the
    # in-memory NSO-mediated stores. Audit 0.1: this races against any
    # in-flight reader, so library callers default to False (additive
    # bootstrap that no-ops on existing state); the CLI sets True.
    print(f"[bootstrap] generating topology (seed={seed})...")
    if hard_reset:
        reset_port_allocator()  # deterministic re-runs of the CLI
    topology = generate_topology(seed=seed)
    print(f"[bootstrap]   devices: {len(topology.devices)} (OBS-owned)")
    print(f"[bootstrap]   links:   {len(topology.links)}")

    print("[bootstrap] generating BSS (customers + services)...")
    customers, services = generate_bss(seed=seed)

    # Integrate BRANCH_CE devices into topology — now done in BSS layer.
    tier_lookup = {c.id: c.tier for c in customers}
    topology = integrate_branches_into_topology(topology, tier_lookup, seed=seed)
    write_topology(topology, MANIFEST_DIR / "topology.json")
    print(f"[bootstrap]   devices (with BRANCH_CE): {len(topology.devices)}")
    print(f"[bootstrap]   links   (with local_loop): {len(topology.links)}")
    print(f"[bootstrap]   hash:    {topology_hash(topology)[:12]}...")
    print("[bootstrap]   resolving service paths over topology...")
    services = resolve_all_service_paths(topology, services)
    paths_resolved = sum(1 for s in services if s.service_path)
    print(f"[bootstrap]   resolved {paths_resolved}/{len(services)} service paths")

    _write_json(MANIFEST_DIR / "customers.json", [asdict(c) for c in customers])
    _write_json(MANIFEST_DIR / "services.json", [asdict(s) for s in services])

    print("[bootstrap] loading into Neo4j client...")
    neo4j_client().load_topology(topology)
    print("[bootstrap] loading into Postgres client...")
    pg_client().upsert_customers(customers)
    pg_client().upsert_services(services)

    print(f"[bootstrap] seeding {seed_history_days}d historian"
          f" (max {max_history_links} links to keep first-run fast)...")
    counts = seed_history(
        topology, seed=seed, days=seed_history_days, max_links=max_history_links,
    )
    print(f"[bootstrap]   wrote history for {len(counts)} links"
          f" ({sum(counts.values())} samples total)")

    anchor_count = sum(1 for c in customers if c.is_anchor)
    summary = {
        "seed": seed,
        "topology_hash": topology_hash(topology),
        "device_count": len(topology.devices),
        "link_count": len(topology.links),
        "customer_count": len(customers),
        "anchor_customer_count": anchor_count,
        "background_customer_count": len(customers) - anchor_count,
        "service_count": len(services),
        "services_with_path": paths_resolved,
        "historian_links": len(counts),
        "historian_samples_total": sum(counts.values()),
    }
    _write_json(MANIFEST_DIR / "summary.json", summary)
    print(f"[bootstrap] manifest written to {MANIFEST_DIR}")
    return summary


if __name__ == "__main__":
    # CLI entrypoint is the only safe place for the global reset.
    main(hard_reset=True)
