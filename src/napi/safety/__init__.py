"""Declarative safety gate.

Per `docs_netgraph/05-safety_constraints.md`: constraints YAML walked
top-down at plan creation + re-checked at execution time.
"""

from __future__ import annotations

from src.napi.safety.evaluator import (
    SafetyOutcome,
    SafetyResult,
    evaluate,
    load_constraints,
)

__all__ = ["SafetyOutcome", "SafetyResult", "evaluate", "load_constraints"]
