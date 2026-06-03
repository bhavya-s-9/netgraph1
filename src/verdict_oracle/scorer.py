"""Verdict scoring.

Per `docs_netgraph/05-verdict_oracle.md` § Verdict rules +
`05-verdict_field_tolerance.md` 4-field scorer (with intent
equivalence). Returns one of:
  MATCH | PARTIAL_MATCH | MISMATCH | UNVERIFIED | HUMAN_APPROVED
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from src.verdict_oracle.canonicalisation import (
    canonical_category,
    canonical_hostname,
    canonical_intent,
    canonical_interface,
    intents_equivalent,
)

Verdict = Literal[
    "MATCH", "PARTIAL_MATCH", "MISMATCH", "UNVERIFIED", "HUMAN_APPROVED",
]

# Canonical value written by /sim/faults/clear and read by the scorer.
# Shared here to avoid a hidden coupling to the sim backend's string literal.
OPERATOR_CLEAR_VALUE = "operator_clear"


@dataclass(slots=True)
class ScoreResult:
    verdict: Verdict
    score: int
    total: int
    field_results: dict[str, bool]


def score(
    *,
    ticket: dict[str, Any],
    diagnosis: dict[str, Any] | None,
) -> ScoreResult:
    """Compute the verdict.

    Args:
        ticket: `VerdictTicket` carrying ground truth.
        diagnosis: agent's diagnosis or None.
    """
    cleared_by = str(ticket.get("cleared_by") or "")
    if diagnosis is None:
        if cleared_by == OPERATOR_CLEAR_VALUE:
            return ScoreResult(
                verdict="HUMAN_APPROVED", score=0, total=0, field_results={},
            )
        return ScoreResult(
            verdict="UNVERIFIED", score=0, total=0, field_results={},
        )

    field_results: dict[str, bool] = {}
    score_val = 0
    total = 0

    # Device match.
    total += 1
    field_results["primary_device"] = (
        canonical_hostname(ticket.get("primary_device"))
        == canonical_hostname(diagnosis.get("primary_device"))
    )
    if field_results["primary_device"]:
        score_val += 1

    # Interface match (if ticket carries one).
    if ticket.get("primary_interface") is not None:
        total += 1
        field_results["primary_interface"] = (
            canonical_interface(ticket.get("primary_interface"))
            == canonical_interface(diagnosis.get("primary_interface"))
        )
        if field_results["primary_interface"]:
            score_val += 1

    # Category match.
    total += 1
    field_results["fault_category"] = (
        canonical_category(ticket.get("fault_category"))
        == canonical_category(diagnosis.get("fault_category"))
    )
    if field_results["fault_category"]:
        score_val += 1

    # Intent equivalence (4th field).
    if ticket.get("intent_for_resolution") and diagnosis.get("proposed_intent"):
        total += 1
        equivalent = intents_equivalent(
            ticket.get("intent_for_resolution"),
            diagnosis.get("proposed_intent"),
        )
        field_results["intent_equivalence"] = equivalent
        if equivalent:
            score_val += 1

    ratio = score_val / total if total else 0.0
    if ratio == 1.0:
        verdict: Verdict = "MATCH"
    elif ratio >= 0.66:
        # 0.66 ≈ 2/3: 2-of-3 required fields correct → PARTIAL_MATCH.
        # 2-of-4 (0.5) falls below the threshold → MISMATCH. Deliberate.
        verdict = "PARTIAL_MATCH"
    else:
        verdict = "MISMATCH"
    return ScoreResult(
        verdict=verdict, score=score_val, total=total, field_results=field_results,
    )


# canonical_intent exposed indirectly via intents_equivalent.
_ = canonical_intent


__all__ = ["ScoreResult", "Verdict", "score"]
