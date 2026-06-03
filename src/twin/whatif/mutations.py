"""What-if mutation types.

Each mutation is a small Pydantic record that the engine applies to a
**copied** subgraph in memory — never to the live Neo4j store. See
`docs_netgraph/06-algorithm_notes.md` § "What-if subgraph mutation".

Mutation set per Iter 4 decision #9:

- `device_down` / `device_up`            — flip oper_status
- `link_down` / `link_up`                — flip link oper_status
- `link_metric_change`                   — adjust ISIS/OSPF metric
- `site_down`                            — every device at a site DOWN
- `add_device`                           — greenfield capacity planning
- `add_link`                             — new link between two devices
- `link_upgrade`                         — bandwidth bump on an edge
- `service_provisioning`                 — "can I sell N Gbps A→B?"
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

MutationKind = Literal[
    "device_down", "device_up",
    "link_down", "link_up",
    "link_metric_change",
    "site_down",
    "add_device", "add_link", "link_upgrade",
    "service_provisioning",
]


class Mutation(BaseModel):
    """One what-if mutation. Pydantic v2; extra fields tolerated for forward-compat."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    kind: MutationKind
    # Common selectors — different kinds use different subsets.
    device: str | None = None
    site_id: str | None = Field(default=None, alias="site")
    link_a: str | None = None
    link_b: str | None = None
    metric: int | None = None
    new_role: str | None = None
    new_vendor: str | None = None
    new_link_type: str | None = None
    new_bandwidth_gbps: float | None = None
    # add_link SR/FlexAlgo/latency attrs (H26)
    latency_ms: float | None = None
    sr_policy_id: str | None = None

    # service_provisioning query
    service_src: str | None = None
    service_dst: str | None = None
    requested_bandwidth_gbps: float | None = None
    sla_target_latency_ms: float | None = None
    # routing_mode (Decision 2, 2026-06-01) — selects ISIS / SR Policy /
    # FlexAlgo when picking the path. Defaults to None → engine uses ISIS.
    routing_mode: Literal["isis", "sr_policy", "flex_algo"] | None = None
    flex_algo_id: int = 128

    # Free-form payload for callers wanting to pass extra context.
    extra: dict[str, Any] = Field(default_factory=dict)


__all__ = ["Mutation", "MutationKind"]
