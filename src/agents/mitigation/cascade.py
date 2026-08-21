"""Cascade walker — trace a fault from alarm/device/link down to affected customers.

Produces an ordered layer chain the agent can render as a "Why" narrative:

    alarm on R7  →  device R7 (PAR)  →  link L-042 (PAR-FRA)
                 →  3 services touched  →  2 customers affected

The walk uses only refs already modelled in Twin — no new data. Any layer that
can't be resolved returns an empty list for that step (walker keeps going with
what it has), so a device-only anchor still produces a useful chain.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class CascadeStep:
    layer: str            # "alarm" | "device" | "link" | "service" | "customer"
    ref_id: str
    label: str            # human-readable
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class Cascade:
    steps: list[CascadeStep] = field(default_factory=list)
    anchor: str = ""      # what the caller passed in ("device", "link", "alarm")

    def to_dict(self) -> dict[str, Any]:
        return {
            "anchor": self.anchor,
            "n_steps": len(self.steps),
            "chain": [
                {
                    "layer": s.layer,
                    "ref_id": s.ref_id,
                    "label": s.label,
                    "detail": s.detail,
                }
                for s in self.steps
            ],
        }


def _device_pop(hostname: str) -> str:
    return hostname.split("-", 1)[0] if hostname else ""


def walk(
    *,
    device: str | None = None,
    link_id: str | None = None,
    alarm_code: str | None = None,
    alarm_site: str | None = None,
) -> Cascade:
    """Walk from the caller's anchor down to affected customers.

    At least one of `device`, `link_id`, or `alarm_code`+`alarm_site` must be
    provided. Missing layers are skipped, not fabricated.
    """
    from src.solver.graph import topology
    from src.twin.store.postgres_client import client as pg_client

    chain: list[CascadeStep] = []
    anchor = "unknown"

    # Layer 1: alarm (if provided)
    if alarm_code:
        anchor = "alarm"
        chain.append(CascadeStep(
            layer="alarm",
            ref_id=alarm_code,
            label=f"{alarm_code}" + (f" @ {alarm_site}" if alarm_site else ""),
            detail={"site": alarm_site} if alarm_site else {},
        ))

    # Layer 2: device (either passed in or derivable from alarm_site)
    if device:
        if anchor == "unknown":
            anchor = "device"
        chain.append(CascadeStep(
            layer="device",
            ref_id=device,
            label=device,
            detail={"pop": _device_pop(device)},
        ))

    # Layer 3: link (endpoints resolved via graph if the link_id is known)
    link_endpoints: tuple[str, str] | None = None
    if link_id:
        if anchor == "unknown":
            anchor = "link"
        view = topology()
        g = view.graph
        endpoints_found: tuple[str, str] | None = None
        for u, v, k in g.edges(keys=True):
            if g.edges[u, v, k].get("link_id") == link_id:
                endpoints_found = (str(u), str(v))
                break
        link_endpoints = endpoints_found
        pops = (
            f"{_device_pop(endpoints_found[0])}-{_device_pop(endpoints_found[1])}"
            if endpoints_found else "?"
        )
        chain.append(CascadeStep(
            layer="link",
            ref_id=link_id,
            label=f"{link_id} ({pops})",
            detail={
                "endpoint_a": endpoints_found[0] if endpoints_found else None,
                "endpoint_b": endpoints_found[1] if endpoints_found else None,
            },
        ))

    # Layer 4: services touched
    pg = pg_client()
    services: list[Any] = []
    if link_endpoints is not None:
        services = pg.services_traversing_link(link_endpoints[0], link_endpoints[1])
    elif device:
        services = pg.services_traversing_device(device)

    for s in services[:25]:  # cap payload
        chain.append(CascadeStep(
            layer="service",
            ref_id=s.id,
            label=f"{s.id} ({s.service_class}, {s.bandwidth_gbps} Gbps)",
            detail={
                "customer_id": s.customer_id,
                "service_class": s.service_class,
                "bandwidth_gbps": s.bandwidth_gbps,
                "monthly_charge_eur": s.monthly_recurring_charge_eur,
            },
        ))

    # Layer 5: distinct customers
    seen: set[str] = set()
    for s in services:
        if s.customer_id in seen:
            continue
        seen.add(s.customer_id)
        cust = pg.get_customer(s.customer_id)
        chain.append(CascadeStep(
            layer="customer",
            ref_id=s.customer_id,
            label=(cust.name if cust else s.customer_id),
            detail={
                "tier": (cust.tier if cust else None),
                "is_anchor": (cust.is_anchor if cust else False),
            },
        ))

    return Cascade(steps=chain, anchor=anchor)
