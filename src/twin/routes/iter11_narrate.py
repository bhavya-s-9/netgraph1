"""Iter 11 C10 — POST /twin/what-if/narrate.

Un-503s the existing endpoint per `netoai_parity_gaps.md` row C10. For
Iter 11 alone, this route returns a **deterministic Markdown skeleton**
built from the structured what-if impact object. The real LLM call is
wired in Iter 12 via the Planning Agent narration path.

Doc reference: `docs_netgraph/Neto Ai_Demo/netoai_analysis.md` § 2.2
mandates the per-section drill-down + Final Verdict shape; the
markdown_validator (D7) gates the agent path on that shape.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from src.twin.whatif import Mutation, get_engine

router = APIRouter(prefix="/twin/what-if", tags=["twin", "iter11", "what-if"])


class NarrateRequest(BaseModel):
    mutations: list[Mutation] = Field(min_length=1)


def _format_skeleton(impact: dict[str, Any]) -> str:
    summary = impact.get("summary") or {}
    broken = impact.get("broken_paths") or []
    rerouted = impact.get("rerouted_paths") or []
    warnings = impact.get("capacity_warnings") or []

    lines: list[str] = []
    lines.append("## What-If Impact Narration")
    lines.append("")
    lines.append("### Scenario Overview")
    lines.append(
        f"- Mutations applied: **{len(impact.get('mutations') or [])}**"
    )
    lines.append(
        f"- Devices marked DOWN: **{summary.get('devices_down', 0)}**"
    )
    lines.append("")

    lines.append("### Path Selection")
    if rerouted:
        for i, r in enumerate(rerouted, start=1):
            lines.append(
                f"#### Path {i}: {r.get('service_src')} → {r.get('service_dst')}"
            )
            lines.append(
                f"- Feasible without upgrade: "
                f"`{r.get('feasible_without_upgrade')}`"
            )
            lines.append(
                f"- Routing mode: `{r.get('routing_mode', 'isis')}`"
            )
    else:
        lines.append("- No service-provisioning queries in the mutation set.")
    lines.append("")

    lines.append("### Per-Path Bottlenecks")
    if warnings:
        for w in warnings:
            lines.append(
                f"- `{w.get('from')}` ↔ `{w.get('to')}` "
                f"({w.get('util_pct')}% util on {w.get('bandwidth_gbps')} Gbps "
                f"— **{w.get('level')}**)"
            )
    else:
        lines.append("- No capacity warnings detected post-mutation.")
    lines.append("")

    lines.append("### Customer Impact")
    if broken:
        for b in broken:
            lines.append(
                f"- Broken path `{b.get('service_src')}` → `{b.get('service_dst')}` "
                f"({b.get('reason')})"
            )
    else:
        lines.append("- No services were left without a viable path.")
    lines.append("")

    lines.append("### Key Observations")
    lines.append(
        f"- {summary.get('rerouted_paths', 0)} path(s) re-evaluated, "
        f"{summary.get('broken_paths', 0)} broken, "
        f"{summary.get('capacity_warnings', 0)} capacity warning(s)."
    )
    lines.append("")

    lines.append("### Recommendations")
    if warnings:
        lines.append("- Schedule upgrades on the warned links above (sorted by util).")
    if broken:
        lines.append("- Investigate the broken services for re-routing options.")
    if not warnings and not broken:
        lines.append("- No operator action required.")
    lines.append("")

    lines.append("## Final Verdict")
    if broken:
        lines.append(
            "**Service break detected.** Mutation set is NOT safe to commit "
            "without follow-up planning."
        )
    elif warnings:
        lines.append(
            "**Capacity warnings raised.** Mutation set is committable but "
            "schedule capacity upgrades before peak."
        )
    else:
        lines.append(
            "**Mutation set looks safe.** No broken paths or capacity warnings."
        )
    return "\n".join(lines)


@router.post("/narrate")
async def post_narrate(body: NarrateRequest) -> dict[str, Any]:
    engine = get_engine()
    report = await engine.evaluate(body.mutations)
    impact = report.to_dict()
    markdown = _format_skeleton(impact)
    return {
        "mutations_count": len(body.mutations),
        "narration_source": "iter11_skeleton",
        "markdown_response": markdown,
        "impact": impact,
    }


__all__ = ["router"]
