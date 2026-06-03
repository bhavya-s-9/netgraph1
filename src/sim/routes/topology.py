"""Sim topology endpoints. Per `docs_netgraph/09-api_reference.md`."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from src.sim.device_registry import get_registry
from src.sim.state import get_state
from src.sim.topology.cities import ALL_SITES
from src.sim.topology.manifest import to_tmf639

router = APIRouter(prefix="/sim", tags=["sim"])


@router.get("/info")
async def sim_info() -> dict[str, Any]:
    state = get_state()
    if state is None:
        return {"ready": False}
    return {
        "ready": state.ready,
        "seed": state.topology.seed,
        "profile": state.topology.profile,
        "devices": state.topology.device_count,
        "links": state.topology.link_count,
        "customers": len(state.bss.customers),
        "services": len(state.bss.services),
        "topology_hash": state.topology.topology_hash(),
        "sites_hash": state.topology.sites_hash,
    }


@router.get("/topology")
async def sim_topology() -> dict[str, Any]:
    state = get_state()
    if state is None:
        raise HTTPException(503, "sim not ready")
    return to_tmf639(state.topology, state.plan)


@router.get("/topology/devices")
async def sim_topology_devices(
    site: str | None = None,
    role: str | None = None,
    vendor: str | None = None,
    limit: int = 1000,
    offset: int = 0,
) -> dict[str, Any]:
    reg = get_registry()
    devices = reg.all()
    if site:
        devices = [d for d in devices if d.site_id == site]
    if role:
        devices = [d for d in devices if d.role == role]
    if vendor:
        devices = [d for d in devices if d.vendor == vendor]
    total = len(devices)
    page = devices[offset : offset + limit]
    return {
        "total": total,
        "items": [d.public_view() for d in page],
    }


@router.get("/topology/device/{hostname}")
async def sim_topology_device(hostname: str) -> dict[str, Any]:
    reg = get_registry()
    d = reg.get(hostname)
    if d is None:
        raise HTTPException(404, "device_not_found")
    return d.public_view()


@router.get("/topology/sites")
async def sim_topology_sites() -> dict[str, Any]:
    return {
        "items": [
            {
                "id": s.id,
                "city": s.city,
                "country": s.country,
                "region": s.region,
                "lat": s.lat,
                "lon": s.lon,
                "weather_zone": s.weather_zone,
                "tier": str(s.tier),
                "timezone": s.timezone,
            }
            for s in ALL_SITES
        ]
    }


@router.get("/topology/links")
async def sim_topology_links(
    device: str | None = None,
    link_type: str | None = None,
    limit: int = 1000,
    offset: int = 0,
) -> dict[str, Any]:
    state = get_state()
    if state is None:
        raise HTTPException(503, "sim not ready")
    links = list(state.topology.links)
    if device:
        links = [l for l in links if device in (l.device_a, l.device_b)]
    if link_type:
        links = [l for l in links if l.link_type == link_type]
    total = len(links)
    page = links[offset : offset + limit]
    return {
        "total": total,
        "items": [
            {
                "device_a": l.device_a,
                "device_b": l.device_b,
                "link_type": l.link_type,
                "interface_a": l.local_interface_a,
                "interface_b": l.local_interface_b,
                "bandwidth_gbps": l.bandwidth_gbps,
                "isis_metric": l.isis_metric,
                "ospf_cost": l.ospf_cost,
            }
            for l in page
        ],
    }


@router.post("/reset")
async def sim_reset() -> dict[str, str]:
    """Clear all state and rebuild from the configured seed."""
    from src.sim.bootstrap import bootstrap_sim, teardown_sim

    teardown_sim()
    bootstrap_sim()
    return {"status": "rebuilt"}


__all__ = ["router"]
