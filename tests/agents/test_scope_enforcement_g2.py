"""Iter 14 G2 — scope_devices enforcement audit.

Walks every tool in `src.agents.tools.ALL_TOOLS`, calls it with a
device that's NOT in `scope_devices`, asserts the response is a
documented refusal (for device_scoped / endpoint_scoped tools) or
that the tool's classification matches the SCOPE_POLICY catalogue.

The catalogue + this test together are the audit. A new tool landing
without a catalogue entry fails `test_every_tool_has_a_scope_policy`.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.agents.tools import ALL_TOOLS
from src.agents.tools.scope_enforcement_audit import (
    SCOPE_POLICY,
    is_refusal,
)


@pytest.mark.fast
def test_every_tool_has_a_scope_policy() -> None:
    """A new tool added to ALL_TOOLS without a SCOPE_POLICY entry is
    an audit failure — the auditor catches every tool by construction."""
    missing = set(ALL_TOOLS) - set(SCOPE_POLICY)
    assert missing == set(), (
        f"tools without a scope policy: {sorted(missing)}; add an entry "
        "to SCOPE_POLICY in src/agents/tools/scope_enforcement_audit.py"
    )


@pytest.mark.fast
def test_no_orphan_scope_policies() -> None:
    """A SCOPE_POLICY entry that doesn't match a real tool means the
    catalogue is stale — fix the rename."""
    orphans = set(SCOPE_POLICY) - set(ALL_TOOLS)
    assert orphans == set(), (
        f"SCOPE_POLICY entries with no matching tool: {sorted(orphans)}"
    )


def _binding(tool_name: str) -> Any:
    binding = ALL_TOOLS.get(tool_name)
    assert binding is not None, tool_name
    return binding


def _impl(binding: Any) -> Any:
    """ToolBinding from `src.agents.llm.schema` exposes `.impl` (the
    awaitable). Be lenient about the attribute name across refactors."""
    for attr in ("impl", "func", "callable_", "callable"):
        if hasattr(binding, attr):
            return getattr(binding, attr)
    raise AttributeError(f"no impl on binding {binding!r}")


@pytest.mark.fast
@pytest.mark.parametrize(
    "tool_name",
    sorted(
        name for name, p in SCOPE_POLICY.items()
        if p.scope_class == "device_scoped"
    ),
)
async def test_device_scoped_tools_refuse_out_of_scope(
    tool_name: str,
) -> None:
    """Every device_scoped tool must refuse a target outside
    `scope_devices`."""
    policy = SCOPE_POLICY[tool_name]
    assert policy.device_arg, tool_name
    impl = _impl(_binding(tool_name))
    if policy.device_in_params:
        # NAPI tools — signature: (intent_id, params, *, scope_devices)
        response = await impl(
            policy.napi_test_intent or "interface_shutdown",
            {policy.device_arg: "OUT-OF-SCOPE-HOST-01"},
            scope_devices=["IN-SCOPE-HOST-01"],
        )
    else:
        kwargs: dict[str, Any] = {
            policy.device_arg: "OUT-OF-SCOPE-HOST-01",
            "scope_devices": ["IN-SCOPE-HOST-01"],
        }
        response = await impl(**kwargs)
    assert is_refusal(response), (
        f"{tool_name} returned {response!r} instead of a scope refusal"
    )
    if policy.expected_refusal_reasons:
        assert response.get("reason") in policy.expected_refusal_reasons


@pytest.mark.fast
@pytest.mark.parametrize(
    "tool_name",
    sorted(
        name for name, p in SCOPE_POLICY.items()
        if p.scope_class == "endpoint_scoped"
    ),
)
async def test_endpoint_scoped_tools_refuse_out_of_scope(
    tool_name: str,
) -> None:
    """Every endpoint_scoped tool must refuse when either endpoint is
    outside `scope_devices`."""
    policy = SCOPE_POLICY[tool_name]
    assert len(policy.endpoint_args) == 2, tool_name
    impl = _impl(_binding(tool_name))
    a_arg, b_arg = policy.endpoint_args
    # `b` is out of scope.
    kwargs: dict[str, Any] = {
        a_arg: "IN-SCOPE-HOST-01",
        b_arg: "OUT-OF-SCOPE-HOST-02",
        "scope_devices": ["IN-SCOPE-HOST-01"],
    }
    response = await impl(**kwargs)
    assert is_refusal(response), (
        f"{tool_name} accepted out-of-scope endpoint: {response!r}"
    )
    if policy.expected_refusal_reasons:
        assert response.get("reason") in policy.expected_refusal_reasons


@pytest.mark.fast
def test_fleet_wide_tools_are_documented() -> None:
    """Every `fleet_wide` policy entry must carry a rationale — the
    audit's job is to make these decisions visible, not hide them."""
    for name, policy in SCOPE_POLICY.items():
        if policy.scope_class == "fleet_wide":
            assert policy.rationale, (
                f"fleet_wide tool {name!r} missing rationale; "
                "document WHY scope filtering doesn't apply"
            )
