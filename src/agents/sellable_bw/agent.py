"""D3 SellableBandwidthAgent — honest sellable-bandwidth specialist.

Routed to by D1 nl_router when the prompt asks "how much can we
provision / sell from A to B with redundancy?". Formats the response per
`prompts/sellable_bandwidth/v1.md` D7 shape; Markdown validator gates on
`## Final Verdict` + `### Sellable Bandwidth:` headings.

D10 fold-in: surfaces service_class context for any service intersecting
the scope so the LLM tailors the rationale (CDN tolerates 2 ms blip; 5G
BACKHAUL doesn't).
"""

from __future__ import annotations

from typing import Any

from src.agents._base_agent import BaseLLMAgent
from src.agents.tools import PATH_TOOLS, TWIN_TOOLS


class SellableBandwidthAgent(BaseLLMAgent):
    name = "sellable_bandwidth"
    topics = ("chat.sellable_bw",)
    run_timeout_sec = 60
    escalate_on_error = False
    prompt_dir = "sellable_bandwidth"
    reasoning_mode = None

    tools = {**TWIN_TOOLS, **PATH_TOOLS}

    async def prefetch(self, state: Any) -> dict[str, Any]:
        out: dict[str, Any] = {"scope_summary": []}
        if not state.scope_devices:
            return out
        try:
            from src.twin.algorithms import impact_for
            from src.twin.store.postgres_client import get_pg
        except ImportError:  # pragma: no cover
            return out
        pg = get_pg()
        _CAP = 10
        capped = state.scope_devices[:_CAP]
        if len(state.scope_devices) > _CAP:
            out["scope_cap_notice"] = f"scope capped at {_CAP}; {len(state.scope_devices) - _CAP} devices excluded"
        for host in capped:
            try:
                svcs = await pg.list_services(device=host, limit=5)
            except Exception:  # noqa: BLE001
                continue
            for svc in svcs:
                svc_class = svc.get("service_class")
                if not svc_class:
                    continue
                try:
                    rule = impact_for(svc_class).to_dict()
                except KeyError:
                    rule = None
                out["scope_summary"].append({
                    "device": host,
                    "service_id": svc.get("id"),
                    "service_class": svc_class,
                    "service_class_rule": rule,
                })
        return out


__all__ = ["SellableBandwidthAgent"]
