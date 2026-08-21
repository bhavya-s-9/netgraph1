"""Derived link view — computes reliability + provisioning_class at read time.

These are not stored on TopoLink (per architecture §A3/A4) — they're derived
from utilization counter history + downtime accumulator. Phase 0 returns
reasonable synthesized values; Phase 1 will source from real historian queries.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Literal

from src.sim.topology.models import TopoLink

ProvisioningClass = Literal["bottleneck", "healthy", "over_provisioned"]


@dataclass(frozen=True, slots=True)
class TopoLinkView:
    link: TopoLink
    reliability_3m_pct: float          # rolling 3-month reliability (synthesized)
    provisioning_class: ProvisioningClass
    current_utilization_pct: float


def _deterministic_reliability(link_id: str) -> float:
    """Stable per-link reliability synthesized from link_id hash."""
    h = hashlib.sha256(link_id.encode("utf-8")).digest()
    raw = int.from_bytes(h[:4], "big") / 0xFFFFFFFF  # 0..1
    return 99.5 + raw * 0.499                         # 99.5–99.999


def _deterministic_utilization(link_id: str, capacity_gbps: float) -> float:
    """Stable per-link utilization (~10–80%)."""
    h = hashlib.sha256((link_id + ":util").encode("utf-8")).digest()
    raw = int.from_bytes(h[:4], "big") / 0xFFFFFFFF
    return 10.0 + raw * 70.0


def _classify(utilization_pct: float) -> ProvisioningClass:
    if utilization_pct >= 70:
        return "bottleneck"
    if utilization_pct <= 30:
        return "over_provisioned"
    return "healthy"


def view(link: TopoLink) -> TopoLinkView:
    util = _deterministic_utilization(link.link_id or f"{link.a}-{link.b}", link.capacity_gbps)
    return TopoLinkView(
        link=link,
        reliability_3m_pct=_deterministic_reliability(link.link_id or f"{link.a}-{link.b}"),
        provisioning_class=_classify(util),
        current_utilization_pct=util,
    )


def view_all(links: tuple[TopoLink, ...]) -> tuple[TopoLinkView, ...]:
    return tuple(view(l) for l in links)


__all__ = ["ProvisioningClass", "TopoLinkView", "view", "view_all"]
