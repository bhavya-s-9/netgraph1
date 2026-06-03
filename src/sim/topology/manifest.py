"""TMF-639 Resource Inventory manifest serializer.

Per `docs_netgraph/01-topology_algorithms.md` "Persistence after generation"
and `09-api_reference.md` GET /tmf639/...  Returns a JSON-compatible dict
shape suitable for both `GET /sim/topology` (sim-internal view) and TMF-639
(Iter 4).
"""

from __future__ import annotations

from typing import Any

from src.sim.topology.builder import Topology
from src.sim.topology.cities import ALL_SITES
from src.sim.topology.ip_plan import IpBgpPlan


def to_tmf639(topology: Topology, plan: IpBgpPlan) -> dict[str, Any]:
    """Serialise into a TMF-639-friendly resource inventory envelope."""
    addr_by_host = plan.by_hostname
    resources: list[dict[str, Any]] = []
    for d in topology.devices:
        a = addr_by_host.get(d.hostname)
        resources.append(
            {
                "@type": "PhysicalResource",
                "id": d.hostname,
                "name": d.hostname,
                "category": d.role,
                "resourceVersion": d.os_version,
                "place": {"@type": "Site", "id": d.site_id, "region": d.region},
                "resourceCharacteristic": [
                    {"name": "vendor", "value": d.vendor},
                    {"name": "tier", "value": d.tier},
                    *(
                        [
                            {"name": "loopback_ipv4", "value": a.loopback_v4},
                            {"name": "loopback_ipv6", "value": a.loopback_v6},
                            {"name": "management_ipv4", "value": a.mgmt_v4},
                            {"name": "bgp_as", "value": a.bgp_as},
                        ]
                        if a is not None
                        else []
                    ),
                ],
            }
        )

    sites = [
        {
            "@type": "Site",
            "id": s.id,
            "name": s.city,
            "country": s.country,
            "region": s.region,
            "latitude": s.lat,
            "longitude": s.lon,
            "weather_zone": s.weather_zone,
            "tier": str(s.tier),
            "timezone": s.timezone,
        }
        for s in ALL_SITES
    ]

    return {
        "@type": "ResourceInventory",
        "manifest_hash": topology.topology_hash(),
        "sites_hash": topology.sites_hash,
        "seed": topology.seed,
        "profile": topology.profile,
        "device_count": topology.device_count,
        "link_count": topology.link_count,
        "sites": sites,
        "resources": resources,
        "relationships": [
            {
                "@type": "ConnectedTo",
                "a": link.device_a,
                "b": link.device_b,
                "link_type": link.link_type,
                "interface_a": link.local_interface_a,
                "interface_b": link.local_interface_b,
                "bandwidth_gbps": link.bandwidth_gbps,
                "isis_metric": link.isis_metric,
                "ospf_cost": link.ospf_cost,
            }
            for link in topology.links
        ],
    }


__all__ = ["to_tmf639"]
