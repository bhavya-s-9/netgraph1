"""D2 PathAgent — specialist for top-N path queries.

Routed to by the D1 nl_router when the intent is `path`. Formats the
response per `prompts/path/v1.md` D7 NetoAI Markdown shape; the
Markdown validator at `src/agents/llm/markdown_validator.py` gates the
final response on `## Final Verdict` + at least one `### Path` block.

D10 fold-in: when the operator's scope_devices touch a customer service,
the agent's user prompt includes the service_class + sensitivity profile
so the LLM can tailor the rationale (CDN vs 5G_BACKHAUL).
"""

from __future__ import annotations

from typing import Any

from src.agents._base_agent import BaseLLMAgent
from src.agents.tools import PATH_TOOLS, TWIN_TOOLS


class PathAgent(BaseLLMAgent):
    name = "path"
    topics = ("chat.path",)
    run_timeout_sec = 60
    escalate_on_error = False
    prompt_dir = "path"
    reasoning_mode = None  # honour caller's reasoning_mode

    tools = {**TWIN_TOOLS, **PATH_TOOLS}

    async def prefetch(self, state: Any) -> dict[str, Any]:
        """D10 — inject service-class context for any scope_devices that
        host a customer service. Keeps the prompt tight by attaching the
        single best-match service class, not the full catalogue."""
        out: dict[str, Any] = {"scope_summary": []}
        if not state.scope_devices:
            return out
        try:
            from src.twin.algorithms import impact_for
            from src.twin.store.postgres_client import get_pg
        except ImportError:  # pragma: no cover - defensive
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


__all__ = ["PathAgent"]
