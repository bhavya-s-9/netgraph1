"""Typed status sentinels — the audit that mattered.

Every network fact returned by the solver / traffic layer / capacity book now
carries a `status` so callers (agents, API, UI) can distinguish

    known/computed real value 42.0            status="computed"
    genuinely zero                            status="no_traffic" or "computed" + value 0.0
    no path between endpoints                 status="no_path"
    class budget on this path is zero         status="no_class_budget"
    input link/edge not declared to book      status="not_declared"
    infeasible under given constraints        status="infeasible"
    telemetry / traffic layer unavailable     status="unknown"

Never collapse a missing/unknown fact to the literal 0.0 — that was the
core bug this module exists to prevent.
"""

from __future__ import annotations

from enum import Enum


class TraceStatus(str, Enum):
    """Discriminates between a real number, a genuine zero, and every flavour
    of "we don't know". Inherits from `str` so it serialises straight into
    JSON as e.g. `"computed"` — no custom encoder required."""

    COMPUTED       = "computed"
    NO_TRAFFIC     = "no_traffic"
    NO_PATH        = "no_path"
    NO_CLASS_BUDGET = "no_class_budget"
    NOT_DECLARED   = "not_declared"
    INFEASIBLE     = "infeasible"
    UNKNOWN        = "unknown"
    OVERLOADED     = "overloaded"


__all__ = ["TraceStatus"]
