"""Customer Ops Agent (F5.5).

Topic: `situation.promoted`.
Timeout: 60 s.

A9 + D11 fold-ins (2026-06-01): post-validation hook enforces the
`impacted_customers[*].impact_severity` enum + the
`sla_renegotiation_proposals[*]` structure side chat A added to
`prompts/customer_ops/v1_schema.json`. The LLM may under-fill these in
the first pass; this hook deterministically backfills `impact_severity`
from per-service-class thresholds in `data/service_classes.yaml` so the
Iter 8 Customer Ops UI never sees a missing severity cell.
"""

from __future__ import annotations

from typing import Any

from src.agents._base_agent import BaseLLMAgent
from src.agents.orchestrator.agent_base import AgentState
from src.agents.tools import (
    NAPI_TOOLS,
    RAG_TOOLS,
    TWIN_TOOLS,
    WIKI_TOOLS,
)

# Per `data/service_classes.yaml`: how a projected loss/latency point maps
# onto the high/medium/low impact_severity bucket. Used as a backfill rule
# when the LLM doesn't populate `impact_severity` on a row.
_SEVERITY_RULES_DEFAULT = ("low", "medium", "high")


def _bucket_from_threshold(value: float, warn: float, critical: float) -> str:
    if value >= critical:
        return "high"
    if value >= warn:
        return "medium"
    return "low"


def _derive_severity(row: dict[str, Any]) -> str:
    """A9 fold-in: derive impact_severity from per-row projected metrics
    + the sensitivity profile the row carries (populated by the prefetch
    or by the LLM)."""
    profile = row.get("sensitivity_profile") or {}
    proj_latency = row.get("projected_latency_ms")
    if isinstance(proj_latency, (int, float)):
        warn = float(profile.get("latency_warn_ms", 100))
        crit = float(profile.get("latency_critical_ms", 500))
        return _bucket_from_threshold(float(proj_latency), warn, crit)
    proj_loss = row.get("projected_loss_pct")
    if isinstance(proj_loss, (int, float)):
        warn = float(profile.get("loss_warn_pct", 1.0))
        crit = float(profile.get("loss_critical_pct", 5.0))
        return _bucket_from_threshold(float(proj_loss), warn, crit)
    return "low"


class CustomerOpsAgent(BaseLLMAgent):
    name = "customer_ops"
    topics = ("situation.promoted",)
    run_timeout_sec = 60
    escalate_on_error = False
    prompt_dir = "customer_ops"
    reasoning_mode = "explainable"

    tools = {
        **TWIN_TOOLS,
        **NAPI_TOOLS,
        **WIKI_TOOLS,
        **RAG_TOOLS,
    }

    async def post_validate(
        self, state: AgentState, final_output: dict[str, Any], context: dict[str, Any],
    ) -> dict[str, Any]:
        """A9 + D11 backfill."""
        del state, context
        if not isinstance(final_output, dict):
            return final_output

        # A9 — every impacted_customers[*] row gets an impact_severity.
        rows = final_output.get("impacted_customers")
        if isinstance(rows, list):
            for row in rows:
                if not isinstance(row, dict):
                    continue
                sev = row.get("impact_severity")
                if not isinstance(sev, str) or sev.lower() not in (
                    "high", "medium", "low",
                ):
                    row["impact_severity"] = _derive_severity(row)
                else:
                    row["impact_severity"] = sev.lower()

        # D11 — ensure sla_renegotiation_proposals is a list (LLM may emit
        # null when there's no SLA risk; downstream consumers expect []).
        proposals = final_output.get("sla_renegotiation_proposals")
        if proposals is None:
            final_output["sla_renegotiation_proposals"] = []

        return final_output


__all__ = ["CustomerOpsAgent"]
