"""Safety constraint evaluator.

Per `docs_netgraph/05-safety_constraints.md`:

1. Load per-intent constraints + universal blocked-by
2. For an evaluation, build a context dict from the params + twin
3. Walk preconditions (must be true), then blocked_by (must be false),
   then universal_blocked_by
4. Return OK / BLOCKED(reason) / OVERRIDE_REQUIRED(reason)

Expressions are NOT `eval`'d — we parse a small DSL with:
- `<lhs> <op> <rhs>` where op ∈ {==, !=, <, <=, >, >=, in, not in}
- `<lhs>` is a dotted path resolved against `context` (e.g.
  `device.oper_status`, `bgp_neighbor.state`)
- `<rhs>` is a literal string/number/list/bool
- Logical: `and`, `or`, `not`, parentheses
- Function calls: `alternate_paths(device)`, `customer_count(device)`,
  `revenue_at_risk(device)`, `active_situations_on_neighbors(device)`,
  `creates_loop(device, interface, metric)`. Implementations live in
  `safety/functions.py`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml  # type: ignore[import-untyped]
from pydantic import BaseModel, ConfigDict, Field

from src.napi.safety import functions as fn
from src.napi.safety.expr import evaluate_expression

CONSTRAINTS_PATH = Path(__file__).resolve().parent / "constraints.yaml"
UNIVERSAL_PATH = Path(__file__).resolve().parent / "universal.yaml"

SafetyOutcome = Literal["OK", "BLOCKED", "OVERRIDE_REQUIRED", "UNKNOWN_INTENT"]


@dataclass(slots=True)
class SafetyResult:
    """Outcome of a safety evaluation."""

    outcome: SafetyOutcome
    reason: str | None = None
    blocked_by_clause: str | None = None
    override_allowed: bool = False
    override_safety_class: str | None = None
    context: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome,
            "reason": self.reason,
            "blocked_by_clause": self.blocked_by_clause,
            "override_allowed": self.override_allowed,
            "override_safety_class": self.override_safety_class,
        }


class ConstraintSet(BaseModel):
    """One intent constraint set."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    intent: str
    preconditions: list[str] = Field(default_factory=list)
    blocked_by: list[str] = Field(default_factory=list)
    override_allowed: bool = False
    override_safety_class: str | None = None


@lru_cache(maxsize=1)
def load_constraints() -> dict[str, ConstraintSet]:
    raw = yaml.safe_load(CONSTRAINTS_PATH.read_text(encoding="utf-8"))
    constraints = raw if isinstance(raw, list) else raw.get("constraints", [])
    return {
        c["intent"]: ConstraintSet.model_validate(c) for c in constraints
    }


@lru_cache(maxsize=1)
def load_universal() -> list[str]:
    raw = yaml.safe_load(UNIVERSAL_PATH.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        return list(raw.get("universal_blocked_by") or [])
    return list(raw or [])


def evaluate(
    intent_id: str,
    params: dict[str, Any],
    *,
    context: dict[str, Any] | None = None,
) -> SafetyResult:
    """Evaluate the constraint set for `intent_id` against `params + context`.

    `context` is a pre-built dict carrying device/interface/etc state
    (typically materialised from a Twin query before this call). When
    callers don't supply context, the evaluator builds a minimal one
    from params alone, which is enough for params-only checks but not
    for `device.oper_status` style lookups.
    """
    constraints = load_constraints()
    if intent_id not in constraints:
        # H51: distinct outcome so the UI can surface an "unknown intent" badge
        # rather than silently treating it as a hard BLOCKED.
        return SafetyResult(
            outcome="UNKNOWN_INTENT",
            reason=f"unknown intent: {intent_id}",
            blocked_by_clause="unknown_intent",
        )
    constraint = constraints[intent_id]
    ctx = _merge_context(params, context)

    for pre in constraint.preconditions:
        ok = _eval_clause(pre, ctx, on_error=False)
        if not ok:
            return SafetyResult(
                outcome="OVERRIDE_REQUIRED" if constraint.override_allowed
                else "BLOCKED",
                reason=f"precondition failed: {pre}",
                blocked_by_clause=pre,
                override_allowed=constraint.override_allowed,
                override_safety_class=constraint.override_safety_class,
                context=ctx,
            )

    for block in (*constraint.blocked_by, *load_universal()):
        if _eval_clause(block, ctx, on_error=True):
            return SafetyResult(
                outcome="OVERRIDE_REQUIRED" if constraint.override_allowed
                else "BLOCKED",
                reason=f"blocked by: {block}",
                blocked_by_clause=block,
                override_allowed=constraint.override_allowed,
                override_safety_class=constraint.override_safety_class,
                context=ctx,
            )

    return SafetyResult(outcome="OK", context=ctx)


def _merge_context(
    params: dict[str, Any], context: dict[str, Any] | None,
) -> dict[str, Any]:
    """Combine params + caller context.

    Rule: context wins when both define a key (caller has the richer
    twin-derived view). Params fill anything context didn't supply.
    Params keep their bare scalar form under `params.<key>` so the DSL
    can address them either way.
    """
    base: dict[str, Any] = {}
    # Default operator to non-auditor so the universal `operator.role == "auditor"`
    # clause evaluates to False (unblocked) when operator context is absent.
    # Callers that resolve the real operator role (approval route, Iter 9) should
    # pass it explicitly in `context` — it will override this default.
    base["operator"] = {"role": "operator"}
    for k, v in params.items():
        base.setdefault(k, v)
    for k, v in (context or {}).items():
        base[k] = v
    base["params"] = dict(params)
    return base


def _eval_clause(clause: str, ctx: dict[str, Any], *, on_error: bool = False) -> bool:
    """Evaluate one DSL clause.

    on_error controls the fallback when the expression cannot be resolved:
    - False (preconditions): unresolvable field → precondition fails → plan blocked (fail-closed).
    - True  (blocked_by):   unresolvable field → block assumed present → plan blocked (fail-safe).
    """
    try:
        return bool(evaluate_expression(clause, ctx, functions=fn.FUNCTIONS))
    except Exception:
        return on_error


__all__ = [
    "CONSTRAINTS_PATH",
    "ConstraintSet",
    "SafetyOutcome",
    "SafetyResult",
    "UNIVERSAL_PATH",
    "evaluate",
    "load_constraints",
    "load_universal",
]
