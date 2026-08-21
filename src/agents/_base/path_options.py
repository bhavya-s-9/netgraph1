"""Extract structured path options from tool results.

Feasibility / Mitigation / Compare answers routinely evaluate 2–5 candidate
paths and pick one. The UI wants to render each candidate as a polyline
across POPs with the chosen/feasible one visually distinct — dots on a
world map aren't enough.

`solver.paths` and `solver.feasibility` both already return the shape we
need (nodes + link_ids + total_latency_ms + bottleneck_gbps). This module
harvests them into a flat `PathOption` list the front-end can render.

Design:
  * Read-only — no new tool calls.
  * `chosen=True` for paths that solver.feasibility selected (chosen_link_ids
    match) OR for the first path when solver.paths was called alone with
    demand + latency bounds (it returns them ranked).
  * Cap N at 5 — beyond that the map is too busy.
  * Silent on unknown shapes — take what we recognise.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

_MAX_PATHS = 5


def _device_pop(hostname: str) -> str:
    return hostname.split("-", 1)[0].upper() if hostname else ""


@dataclass
class PathOption:
    label: str                          # "Path 1", "Path 2" ...
    nodes: list[str]                    # ordered hostnames
    pops: list[str]                     # ordered POP codes (dedup adjacent)
    link_ids: list[str]                 # ordered segment link_ids
    total_latency_ms: float | None = None
    bottleneck_gbps: float | None = None
    hop_count: int = 0
    feasible: bool | None = None        # from solver.feasibility if known
    chosen: bool = False                # solver picked this one
    carriers: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "nodes": self.nodes,
            "pops": self.pops,
            "link_ids": self.link_ids,
            "total_latency_ms": self.total_latency_ms,
            "bottleneck_gbps": self.bottleneck_gbps,
            "hop_count": self.hop_count,
            "feasible": self.feasible,
            "chosen": self.chosen,
            "carriers": self.carriers,
        }


def _pops_from_nodes(nodes: list[str]) -> list[str]:
    """Ordered POPs, dedup adjacent (PAR-PE-01 → PAR-P-01 both = PAR, count once)."""
    out: list[str] = []
    for n in nodes:
        p = _device_pop(str(n))
        if not p:
            continue
        if not out or out[-1] != p:
            out.append(p)
    return out


def _harvest_solver_paths(result: dict[str, Any]) -> list[PathOption]:
    """solver.paths -> list of PathOption in returned order (ranked)."""
    out: list[PathOption] = []
    paths = result.get("paths")
    if not isinstance(paths, list):
        return out
    for i, p in enumerate(paths):
        if not isinstance(p, dict):
            continue
        nodes = [str(x) for x in (p.get("nodes") or []) if x]
        link_ids = [str(x) for x in (p.get("link_ids") or []) if x]
        if not nodes and not link_ids:
            continue
        out.append(PathOption(
            label=f"Path {i + 1}",
            nodes=nodes,
            pops=_pops_from_nodes(nodes),
            link_ids=link_ids,
            total_latency_ms=(
                float(p["total_latency_ms"])
                if isinstance(p.get("total_latency_ms"), (int, float))
                else None
            ),
            bottleneck_gbps=(
                float(p["bottleneck_gbps"])
                if isinstance(p.get("bottleneck_gbps"), (int, float))
                else None
            ),
            hop_count=max(0, len(nodes) - 1),
            carriers=[str(c) for c in (p.get("carriers") or []) if c],
        ))
    return out


def _harvest_solver_feasibility(result: dict[str, Any]) -> list[PathOption]:
    """solver.feasibility -> chosen paths marked chosen=True + feasible flag."""
    out: list[PathOption] = []
    chosen_link_ids = result.get("chosen_link_ids") or []
    chosen_bws = result.get("chosen_bottleneck_gbps") or []
    feasible = result.get("feasible")
    if not isinstance(chosen_link_ids, list):
        return out
    for i, seg_list in enumerate(chosen_link_ids):
        if not isinstance(seg_list, list) or not seg_list:
            continue
        link_ids = [str(x) for x in seg_list if x]
        bw = None
        if i < len(chosen_bws) and isinstance(chosen_bws[i], (int, float)):
            bw = float(chosen_bws[i])
        out.append(PathOption(
            label=f"Chosen path {i + 1}" if len(chosen_link_ids) > 1 else "Chosen path",
            nodes=[],
            pops=[],
            link_ids=link_ids,
            bottleneck_gbps=bw,
            hop_count=len(link_ids),
            feasible=bool(feasible) if feasible is not None else None,
            chosen=True,
        ))
    return out


def _merge_chosen_into(base: list[PathOption], chosen: list[PathOption]) -> list[PathOption]:
    """If a solver.paths result overlaps a solver.feasibility chosen path
    (same link_ids set), mark the base entry chosen + copy feasibility flag
    rather than duplicating the row on the map."""
    if not chosen:
        return base
    chosen_sets = [(c, frozenset(c.link_ids)) for c in chosen]
    for b in base:
        b_set = frozenset(b.link_ids)
        for c, cs in chosen_sets:
            if b_set == cs and cs:
                b.chosen = True
                b.feasible = c.feasible if c.feasible is not None else b.feasible
                if b.bottleneck_gbps is None and c.bottleneck_gbps is not None:
                    b.bottleneck_gbps = c.bottleneck_gbps
                break
    # Any chosen not matched → append (rare — solver.feasibility ran without
    # a matching solver.paths call).
    matched_link_sets = {frozenset(b.link_ids) for b in base}
    for c in chosen:
        if frozenset(c.link_ids) not in matched_link_sets:
            base.append(c)
    return base


def extract(tool_results: Iterable[dict[str, Any]]) -> list[PathOption]:
    """Walk tool results, harvest path options, mark chosen ones."""
    base: list[PathOption] = []
    chosen: list[PathOption] = []
    for result in tool_results:
        if not isinstance(result, dict):
            continue
        # solver.paths returns `paths: [...]`
        if isinstance(result.get("paths"), list) and result.get("paths"):
            base.extend(_harvest_solver_paths(result))
        # solver.feasibility returns `chosen_link_ids: [[...], ...]`
        if isinstance(result.get("chosen_link_ids"), list):
            chosen.extend(_harvest_solver_feasibility(result))

    merged = _merge_chosen_into(base, chosen)

    # Deduplicate on link_id sequence — a Compare run repeats solver.paths per
    # item and would otherwise create identical rows.
    seen: set[tuple[str, ...]] = set()
    dedup: list[PathOption] = []
    for p in merged:
        key = tuple(p.link_ids)
        if not key or key in seen:
            continue
        seen.add(key)
        dedup.append(p)

    # Rank so chosen paths sort first, then by returned order.
    dedup.sort(key=lambda p: (0 if p.chosen else 1))
    return dedup[:_MAX_PATHS]


__all__ = ["PathOption", "extract"]
