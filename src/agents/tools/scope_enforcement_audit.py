"""scope_devices enforcement audit — Iter 14 G2 (2026-06-01).

Walks every tool registered in `src.agents.tools.ALL_TOOLS` and
classifies it as one of:

  - "device_scoped"   → MUST refuse calls whose target device isn't in
                         `scope_devices`. Refusal shape: dict with
                         `reason` ∈ {"out_of_scope", "device_out_of_scope",
                         "endpoint_out_of_scope"}.
  - "endpoint_scoped" → device-pair queries; MUST refuse when either
                         endpoint sits outside scope.
  - "fleet_wide"      → intentionally not scoped (catalogue reads, wiki
                         retrieval, RAG retrieval, fleet-wide roadmap).
                         Documented on the allowlist below.

The classification table + the auditor function are the source of
truth: `tests/agents/test_scope_enforcement_g2.py` exercises every
tool against this catalogue, so a new tool that lands without an entry
fails the audit.

Per `docs_netgraph/Neto Ai_Demo/netoai_parity_gaps.md` D5 + Iter 14 G2.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ScopeClass = Literal["device_scoped", "endpoint_scoped", "fleet_wide"]

# Field on the tool's positional / keyword args that names the device
# under inspection — used by the test harness to construct an
# out-of-scope call.
@dataclass(frozen=True, slots=True)
class ToolScopePolicy:
    name: str
    scope_class: ScopeClass
    device_arg: str | None = None          # for device_scoped
    endpoint_args: tuple[str, ...] = ()    # for endpoint_scoped
    expected_refusal_reasons: tuple[str, ...] = ()
    rationale: str = ""
    # When True, `device_arg` is a key inside a `params: dict` kwarg
    # (used by napi tools whose signatures are (intent_id, params, *,
    # scope_devices)). The audit harness constructs the params dict
    # itself.
    device_in_params: bool = False
    # The intent_id placeholder used for napi tools in the audit harness.
    napi_test_intent: str | None = None


# Catalogue. Adding a new tool to `ALL_TOOLS` without adding an entry
# here will fail `test_every_tool_has_a_scope_policy`.
SCOPE_POLICY: dict[str, ToolScopePolicy] = {
    # ---- twin tools (device-scoped) ----
    "twin.get_device": ToolScopePolicy(
        name="twin.get_device",
        scope_class="device_scoped",
        device_arg="hostname",
        expected_refusal_reasons=("out_of_scope",),
        rationale="single-device lookup — refuse outside scope",
    ),
    "twin.neighbours": ToolScopePolicy(
        name="twin.neighbours",
        scope_class="device_scoped",
        device_arg="hostname",
        expected_refusal_reasons=("out_of_scope",),
        rationale="device-rooted N-hop walk",
    ),
    "twin.impact": ToolScopePolicy(
        name="twin.impact",
        scope_class="device_scoped",
        device_arg="hostname",
        expected_refusal_reasons=("out_of_scope",),
        rationale="blast-radius read for a device",
    ),
    "twin.services_on_device": ToolScopePolicy(
        name="twin.services_on_device",
        scope_class="device_scoped",
        device_arg="hostname",
        expected_refusal_reasons=("out_of_scope",),
        rationale="lists services touching the device",
    ),
    "twin.customer_services": ToolScopePolicy(
        name="twin.customer_services",
        scope_class="fleet_wide",
        rationale="customer-keyed read; not device-keyed",
    ),
    "twin.what_if": ToolScopePolicy(
        name="twin.what_if",
        scope_class="fleet_wide",
        rationale=(
            "what-if mutations may legitimately introduce new devices "
            "outside the operator's *current* scope; the agent layer "
            "guards mutation authorship, not scope."
        ),
    ),
    "twin.shortest_path": ToolScopePolicy(
        name="twin.shortest_path",
        scope_class="endpoint_scoped",
        endpoint_args=("src", "dst"),
        expected_refusal_reasons=("endpoint_out_of_scope",),
        rationale="src/dst must both be in scope",
    ),
    "twin.alternate_paths": ToolScopePolicy(
        name="twin.alternate_paths",
        scope_class="endpoint_scoped",
        endpoint_args=("src", "dst"),
        expected_refusal_reasons=("endpoint_out_of_scope",),
        rationale="k-shortest endpoint-pair query",
    ),

    # ---- path_tools (endpoint-scoped) ----
    "twin.k_shortest_paths": ToolScopePolicy(
        name="twin.k_shortest_paths",
        scope_class="endpoint_scoped",
        endpoint_args=("src", "dst"),
        expected_refusal_reasons=("endpoint_out_of_scope",),
        rationale="Iter 11 C1 — src/dst must be in scope",
    ),
    "twin.sellable_bandwidth": ToolScopePolicy(
        name="twin.sellable_bandwidth",
        scope_class="endpoint_scoped",
        endpoint_args=("src", "dst"),
        expected_refusal_reasons=("endpoint_out_of_scope",),
        rationale="Iter 11 C2 — sellable verdict on a pair",
    ),
    "twin.upgrade_roadmap": ToolScopePolicy(
        name="twin.upgrade_roadmap",
        scope_class="fleet_wide",
        rationale=(
            "Iter 11 C6 — roadmap is fleet-wide by design (the operator "
            "wants priority across the whole topology, not just scope)."
        ),
    ),

    # ---- napi tools (device-scoped on plan/dry-run/render) ----
    "napi.list_intents": ToolScopePolicy(
        name="napi.list_intents",
        scope_class="fleet_wide",
        rationale="catalogue read; no device parameter",
    ),
    "napi.render": ToolScopePolicy(
        name="napi.render",
        scope_class="device_scoped",
        device_arg="device",
        device_in_params=True,
        napi_test_intent="interface_shutdown",
        expected_refusal_reasons=("device_out_of_scope",),
        rationale="renders a vendor CLI plan for a target device",
    ),
    "napi.dry_run": ToolScopePolicy(
        name="napi.dry_run",
        scope_class="device_scoped",
        device_arg="device",
        device_in_params=True,
        napi_test_intent="interface_shutdown",
        expected_refusal_reasons=("device_out_of_scope",),
        rationale="dry-runs a plan on a target device",
    ),
    "napi.create_plan": ToolScopePolicy(
        name="napi.create_plan",
        scope_class="device_scoped",
        device_arg="device",
        device_in_params=True,
        napi_test_intent="interface_shutdown",
        expected_refusal_reasons=("device_out_of_scope",),
        rationale="creates a real change plan on a target device",
    ),

    # ---- wiki / rag (fleet-wide) ----
    "wiki.retrieve": ToolScopePolicy(
        name="wiki.retrieve",
        scope_class="fleet_wide",
        rationale=(
            "knowledge-base retrieval; results are filtered by relevance "
            "and frontmatter tier, not by device scope."
        ),
    ),
    "rag.retrieve": ToolScopePolicy(
        name="rag.retrieve",
        scope_class="fleet_wide",
        rationale="document retrieval; no device parameter to scope on",
    ),
}


def is_refusal(response: dict) -> bool:
    """A response is a scope refusal when it carries a `reason` field
    matching one of the documented refusal reasons."""
    if not isinstance(response, dict):
        return False
    reason = response.get("reason")
    if not isinstance(reason, str):
        return False
    return reason in {
        "out_of_scope", "device_out_of_scope", "endpoint_out_of_scope",
    }


__all__ = [
    "SCOPE_POLICY",
    "ScopeClass",
    "ToolScopePolicy",
    "is_refusal",
]
