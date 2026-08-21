"""NAPI-Read — port 8004.

Read-only device-state API. Routes:

  GET  /napi/read/config/{hostname}            — RESTCONF-via-NSO config pull
  GET  /napi/read/bgp/{hostname}               — BGP table
  GET  /napi/read/isis/{hostname}              — IS-IS adjacencies
  GET  /napi/read/interfaces/{hostname}        — interface counters
  GET  /napi/read/topology                     — BGP-LS topology snapshot (primary)
  GET  /napi/read/topology/nodes               — BGP-LS node NLRIs
  GET  /napi/read/topology/links               — BGP-LS link NLRIs
  POST /napi/read/snapshot                     — pre-write capture (Phase 4 caller)
  GET  /napi/read/snapshot/{snapshot_id}       — get a captured snapshot
  GET  /napi/read/snapshot/by-host/{hostname}  — list snapshots for a host
  GET  /napi/read/stats                        — cache + budget telemetry
  POST /napi/read/health/bootstrap             — load services from manifest, build targets
  POST /napi/read/health/cadence               — run one probe cadence (sync)
  POST /napi/read/health/inject               — test hook: degrade/down a service
  POST /napi/read/health/heal                  — test hook: heal a service
  GET  /napi/read/health/stats                 — prober stats + summary
  GET  /health
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException

from src.napi.read import bgp_ls
from src.napi.read.auth import require_auth
from src.napi.read.cache import TtlCache
from src.napi.read.drivers import LATENCY_BUDGETS_MS, build_default_registry
from src.napi.read.drivers.base import DriverError, QueryType
from src.napi.read.drivers.sim_driver import _index_by_hostname
from src.napi.read.health_prober import fault_injector
from src.napi.read.probe_scheduler import (
    ProbeScheduler,
    build_targets_from_services,
)
from src.napi.read.snapshot import SnapshotService
from src.twin.store.service_health import store as health_store

app = FastAPI(title="Netgraph NAPI-Read", version="0.3.0")

registry = build_default_registry()
cache = TtlCache()
snapshot_service = SnapshotService(registry=registry)
scheduler = ProbeScheduler(health_store=health_store())

_SERVICES_MANIFEST = Path(__file__).resolve().parents[3] / "data" / "manifest" / "services.json"

_latency_observations: dict[QueryType, list[int]] = {q: [] for q in LATENCY_BUDGETS_MS}


def _record_latency(query: QueryType, elapsed_ms: int) -> None:
    obs = _latency_observations[query]
    obs.append(elapsed_ms)
    if len(obs) > 500:
        del obs[: len(obs) - 500]


def _vendor_of(hostname: str) -> str:
    device = _index_by_hostname().get(hostname)
    if device is None:
        raise HTTPException(status_code=404, detail=f"device {hostname!r} not found")
    return device["vendor"]


async def _fetch_with_cache_and_budget(
    query: QueryType,
    hostname: str,
    fetch_async: Any,
    *,
    tenant_id: str = "default",
) -> Any:
    started = time.perf_counter()
    try:
        result = await cache.get_or_fetch(
            query, hostname, fetch_async, tenant_id=tenant_id
        )
    except DriverError as err:
        raise HTTPException(status_code=502, detail=str(err)) from err
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    _record_latency(query, elapsed_ms)
    return result


@app.get("/napi/read/config/{hostname}")
async def get_config(hostname: str, tenant: str = Depends(require_auth)) -> dict[str, Any]:
    vendor = _vendor_of(hostname)
    driver = registry.get(vendor)
    result = await _fetch_with_cache_and_budget(
        "config", hostname, lambda: driver.get_config(hostname), tenant_id=tenant
    )
    return asdict(result) | {"captured_at": result.captured_at.isoformat()}


@app.get("/napi/read/bgp/{hostname}")
async def get_bgp(hostname: str, tenant: str = Depends(require_auth)) -> dict[str, Any]:
    vendor = _vendor_of(hostname)
    driver = registry.get(vendor)
    result = await _fetch_with_cache_and_budget(
        "bgp_table", hostname, lambda: driver.get_bgp_table(hostname), tenant_id=tenant
    )
    return {
        "hostname": result.hostname,
        "captured_at": result.captured_at.isoformat(),
        "neighbors": [asdict(n) for n in result.neighbors],
    }


@app.get("/napi/read/isis/{hostname}")
async def get_isis(hostname: str, tenant: str = Depends(require_auth)) -> dict[str, Any]:
    vendor = _vendor_of(hostname)
    driver = registry.get(vendor)
    result = await _fetch_with_cache_and_budget(
        "isis_state", hostname, lambda: driver.get_isis_state(hostname), tenant_id=tenant
    )
    return {
        "hostname": result.hostname,
        "area_id": result.area_id,
        "captured_at": result.captured_at.isoformat(),
        "adjacencies": [asdict(a) for a in result.adjacencies],
    }


@app.get("/napi/read/interfaces/{hostname}")
async def get_interfaces(hostname: str, tenant: str = Depends(require_auth)) -> dict[str, Any]:
    vendor = _vendor_of(hostname)
    driver = registry.get(vendor)
    result = await _fetch_with_cache_and_budget(
        "interface_counters",
        hostname,
        lambda: driver.get_interface_counters(hostname),
        tenant_id=tenant,
    )
    return {
        "hostname": result.hostname,
        "captured_at": result.captured_at.isoformat(),
        "interfaces": [
            asdict(i) | {"captured_at": i.captured_at.isoformat()}
            for i in result.interfaces
        ],
    }


@app.get("/napi/read/topology")
def get_topology(tenant: str = Depends(require_auth)) -> dict[str, Any]:
    return bgp_ls.topology_snapshot()


@app.get("/napi/read/topology/nodes")
def list_nodes(tenant: str = Depends(require_auth)) -> dict[str, Any]:
    return {"nodes": [n.payload for n in bgp_ls.list_nodes()]}


@app.get("/napi/read/topology/links")
def list_links(tenant: str = Depends(require_auth)) -> dict[str, Any]:
    return {"links": [link.payload for link in bgp_ls.list_links()]}


@app.get("/napi/read/topology/changes")
def topology_changes(
    since: str | None = None,
    tenant: str = Depends(require_auth),
) -> dict[str, Any]:
    """Audit gap #17: incremental BGP-LS delta since the caller's last hash."""
    return bgp_ls.changes_since(since)


@app.post("/napi/read/snapshot")
async def capture_snapshot(
    payload: dict[str, Any], tenant: str = Depends(require_auth)
) -> dict[str, Any]:
    hostname = payload.get("hostname")
    reason = payload.get("reason", "manual")
    if not isinstance(hostname, str):
        raise HTTPException(status_code=400, detail="hostname required")
    vendor = _vendor_of(hostname)
    snap = await snapshot_service.capture(
        hostname, vendor, reason=reason, tenant_id=tenant
    )
    return asdict(snap) | {"captured_at": snap.captured_at.isoformat()}


@app.get("/napi/read/snapshot/{snapshot_id}")
def get_snapshot(snapshot_id: str, tenant: str = Depends(require_auth)) -> dict[str, Any]:
    snap = snapshot_service.store.get(snapshot_id, tenant_id=tenant)
    if snap is None:
        raise HTTPException(status_code=404, detail="snapshot not found")
    return asdict(snap) | {"captured_at": snap.captured_at.isoformat()}


@app.get("/napi/read/snapshot/by-host/{hostname}")
def snapshots_for_host(
    hostname: str, tenant: str = Depends(require_auth)
) -> dict[str, Any]:
    snaps = snapshot_service.store.list(hostname, tenant_id=tenant)
    return {
        "hostname": hostname,
        "snapshots": [
            asdict(s) | {"captured_at": s.captured_at.isoformat()} for s in snaps
        ],
    }


@app.get("/napi/read/stats")
def stats() -> dict[str, Any]:
    cs = cache.stats
    budgets: dict[str, Any] = {}
    for query, samples in _latency_observations.items():
        if not samples:
            budgets[query] = {
                "budget_ms": LATENCY_BUDGETS_MS[query],
                "samples": 0,
            }
            continue
        sorted_samples = sorted(samples)
        p95_idx = max(0, int(len(sorted_samples) * 0.95) - 1)
        budgets[query] = {
            "budget_ms": LATENCY_BUDGETS_MS[query],
            "samples": len(samples),
            "p50_ms": sorted_samples[len(sorted_samples) // 2],
            "p95_ms": sorted_samples[p95_idx],
            "within_budget_pct": round(
                100 * sum(1 for s in samples if s <= LATENCY_BUDGETS_MS[query]) / len(samples),
                2,
            ),
        }
    return {
        "cache": {
            "hits": cs.hits,
            "misses": cs.misses,
            "invalidations": cs.invalidations,
            "coalesced_waits": cs.coalesced_waits,
            "hit_ratio": (
                round(cs.hits / (cs.hits + cs.misses), 3) if (cs.hits + cs.misses) else None
            ),
        },
        "latency_budgets": budgets,
        "registered_vendors": list(registry.known_vendors()),
        "snapshots": {
            "total": len(snapshot_service.store.list()),
        },
    }


@app.post("/napi/read/reset")
def reset() -> dict[str, str]:
    cache.reset()
    snapshot_service.store.reset()
    for samples in _latency_observations.values():
        samples.clear()
    return {"status": "reset"}


def _load_services() -> list[dict[str, Any]]:
    if not _SERVICES_MANIFEST.exists():
        return []
    return json.loads(_SERVICES_MANIFEST.read_text(encoding="utf-8"))


def _candidate_vantage_pops() -> list[str]:
    pops = {d["site_id"] for d in _index_by_hostname().values()}
    return sorted(p for p in pops if p and len(p) == 3)


@app.post("/napi/read/health/bootstrap")
def bootstrap_health(
    payload: dict[str, Any] | None = None,
    tenant: str = Depends(require_auth),
) -> dict[str, Any]:
    """Build probe targets from the services manifest. Idempotent."""
    body = payload or {}
    limit = int(body.get("limit", 0))
    k = int(body.get("k_vantages", 2))
    services = _load_services()
    if limit > 0:
        services = services[:limit]
    pops = _candidate_vantage_pops()
    targets = build_targets_from_services(services, pops, k=k, tenant_id=tenant)
    scheduler.targets.clear()
    scheduler.health_store.reset()
    for t in targets:
        scheduler.add_target(t)
    return {
        "services_loaded": len(services),
        "targets_built": len(scheduler.targets),
        "candidate_vantage_pops": len(pops),
        "k_vantages": k,
        "pool_too_small_warnings": scheduler.stats.pool_too_small,
    }


@app.post("/napi/read/health/cadence")
async def run_cadence(tenant: str = Depends(require_auth)) -> dict[str, Any]:
    """Run a single probe cadence (sync). Returns counts per verdict."""
    results = await scheduler.tick_once()
    verdicts: dict[str, int] = {
        "green": 0, "yellow": 0, "red": 0, "maintenance": 0
    }
    for r in results:
        verdicts[r.verdict] += 1
    return {
        "cadence": scheduler.stats.cadences,
        "probes_issued": len(results),
        "verdicts": verdicts,
        "rate_limited_total": scheduler.stats.probes_rate_limited,
        "vantage_rotations": scheduler.stats.vantage_rotations,
    }


@app.post("/napi/read/health/inject")
def inject_fault(
    payload: dict[str, Any], tenant: str = Depends(require_auth)
) -> dict[str, Any]:
    """Test/dev hook — degrade or down a service for the next cadence."""
    service_id = payload.get("service_id")
    state = str(payload.get("state", "")).lower()
    if not isinstance(service_id, str) or state not in ("yellow", "red"):
        raise HTTPException(status_code=400, detail="service_id + state in {yellow,red} required")
    if state == "red":
        fault_injector().down_service(service_id)
    else:
        fault_injector().degrade_service(service_id)
    return {"injected": service_id, "state": state}


@app.post("/napi/read/health/heal")
def heal_fault(
    payload: dict[str, Any], tenant: str = Depends(require_auth)
) -> dict[str, Any]:
    service_id = payload.get("service_id")
    if not isinstance(service_id, str):
        raise HTTPException(status_code=400, detail="service_id required")
    fault_injector().heal_service(service_id)
    return {"healed": service_id}


@app.get("/napi/read/health/stats")
def health_stats(tenant: str = Depends(require_auth)) -> dict[str, Any]:
    s = scheduler.stats
    return {
        "cadences": s.cadences,
        "probes_issued": s.probes_issued,
        "probes_rate_limited": s.probes_rate_limited,
        "services_tracked": s.services_tracked,
        "vantage_rotations": s.vantage_rotations,
        "pool_too_small": s.pool_too_small,
        "last_cadence_at": s.last_cadence_at.isoformat() if s.last_cadence_at else None,
        "summary": scheduler.health_store.count_by_status(tenant_id=tenant),
    }


@app.get("/health")
@app.get("/napi/read/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "napi_read"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("src.napi.read.main:app", host="127.0.0.1", port=8004, reload=False)
