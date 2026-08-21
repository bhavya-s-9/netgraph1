"""Twin topology read routes."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException

from src.twin.store.neo4j_client import client as neo4j_client

router = APIRouter(prefix="/twin/topology", tags=["twin", "topology"])


@router.get("/devices")
def list_devices(role: str | None = None, site_id: str | None = None) -> list[dict[str, Any]]:
    devs = neo4j_client().list_devices(role=role, site_id=site_id)
    return [asdict(d) for d in devs]


@router.get("/devices/{hostname}")
def get_device(hostname: str) -> dict[str, Any]:
    d = neo4j_client().get_device(hostname)
    if d is None:
        raise HTTPException(status_code=404, detail=f"unknown device: {hostname}")
    return asdict(d)


@router.get("/links")
def list_links(
    link_type: str | None = None, link_role: str | None = None,
) -> list[dict[str, Any]]:
    links = neo4j_client().list_links(link_type=link_type, link_role=link_role)
    return [asdict(l) for l in links]


@router.get("/link-views")
def list_link_views() -> list[dict[str, Any]]:
    """Derived link reads with reliability_3m_pct + provisioning_class."""
    views = neo4j_client().list_link_views()
    out: list[dict[str, Any]] = []
    for v in views:
        d = asdict(v.link)
        d["reliability_3m_pct"] = v.reliability_3m_pct
        d["provisioning_class"] = v.provisioning_class
        d["current_utilization_pct"] = v.current_utilization_pct
        out.append(d)
    return out


@router.get("/neighbours/{hostname}")
def neighbours(hostname: str) -> list[str]:
    return neo4j_client().neighbours_of(hostname)


@router.get("/paths")
def k_shortest(src: str, dst: str, k: int = 5) -> list[list[str]]:
    return neo4j_client().k_shortest_paths(src, dst, k=k)
