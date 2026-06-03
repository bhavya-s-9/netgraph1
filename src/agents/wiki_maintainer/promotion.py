"""Wiki promotion algorithm.

Per `docs_netgraph/07-wiki_spec.md` § Promotion algorithm + § Reconfirmation
count + `docs_netgraph/06-algorithm_notes.md` § is_promotable.

Gate (F7.3):
    status == CLOSED
  ∧ confidence_at_close == HIGH
  ∧ verdict in {MATCH, HUMAN_APPROVED}
  ∧ every NAPI action graded VALID
  ∧ twin reconverged within SLA
  ∧ rollback_count == 0
  ∧ safety_override_count == 0

Tier promotion (07-wiki_spec.md § Reconfirmation count):
  provisional → verified  when reconfirmation_count ≥ 3
  verified → golden       operator action only (NOT auto)

Tier demotion (07-wiki_spec.md § Decay):
  decay_score in [0.7, 0.9)  → verified → provisional
  decay_score ≥ 0.9          → archive

The actual git writes happen in `wiki_maintainer/writer.py`; this module
only decides gate + tier transitions.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

WikiTier = Literal["provisional", "verified", "golden", "archive"]
PromotionGate = Literal[
    "ok",
    "not_closed",
    "low_confidence",
    "verdict_failed",
    "invalid_napi_action",
    "twin_not_reconverged",
    "rollback_occurred",
    "safety_override_used",
]

# Per 07-wiki_spec.md § Reconfirmation count.
RECONFIRM_TO_VERIFIED: int = 3

# Per 07-wiki_spec.md § Decay rules.
DECAY_DEMOTE_THRESHOLD: float = 0.7
DECAY_ARCHIVE_THRESHOLD: float = 0.9


@dataclass(slots=True)
class PromotionDecision:
    """Outcome of the promotion gate check."""

    eligible: bool
    gate: PromotionGate
    reason: str | None = None


def evaluate_promotion_gate(situation: dict[str, Any]) -> PromotionDecision:
    """Apply the F7.3 gate to a closed-Situation dict.

    `situation` is the JSON-ish dict shape coming off the situations
    store + audit chain summary. Keys checked:
      - status                                                      (str)
      - confidence | confidence_at_close                            (str)
      - verdict                                                     (str)
      - napi_actions: list[{graded_status: str}]                    (list)
      - twin_reconverged_within_sla                                 (bool)
      - rollback_count                                              (int)
      - safety_override_count                                       (int)
    """
    status = situation.get("status")
    if status != "CLOSED":
        return PromotionDecision(
            eligible=False, gate="not_closed",
            reason=f"status={status!r}, expected CLOSED",
        )
    confidence = (
        situation.get("confidence_at_close")
        or situation.get("confidence")
    )
    if confidence != "HIGH":
        return PromotionDecision(
            eligible=False, gate="low_confidence",
            reason=f"confidence={confidence!r}, expected HIGH",
        )
    verdict = situation.get("verdict")
    if verdict not in ("MATCH", "HUMAN_APPROVED"):
        return PromotionDecision(
            eligible=False, gate="verdict_failed",
            reason=f"verdict={verdict!r}",
        )
    actions = situation.get("napi_actions") or []
    if isinstance(actions, list):
        for a in actions:
            if not isinstance(a, dict):
                continue
            if a.get("graded_status") != "VALID":
                return PromotionDecision(
                    eligible=False, gate="invalid_napi_action",
                    reason=f"action {a.get('intent', '?')} graded "
                           f"{a.get('graded_status')!r}",
                )
    if not bool(situation.get("twin_reconverged_within_sla", False)):
        return PromotionDecision(
            eligible=False, gate="twin_not_reconverged",
        )
    rollback = int(situation.get("rollback_count", 0) or 0)
    if rollback > 0:
        return PromotionDecision(
            eligible=False, gate="rollback_occurred",
            reason=f"rollback_count={rollback}",
        )
    overrides = int(situation.get("safety_override_count", 0) or 0)
    if overrides > 0:
        return PromotionDecision(
            eligible=False, gate="safety_override_used",
            reason=f"safety_override_count={overrides}",
        )
    return PromotionDecision(eligible=True, gate="ok")


def maybe_promote_tier(
    current_tier: WikiTier,
    reconfirmation_count: int,
) -> WikiTier:
    """Decide tier promotion (provisional → verified) on reconfirmation.

    Golden is operator-only (see 07-wiki_spec.md § Golden tier) — never
    auto-promoted here.
    """
    if current_tier == "provisional" and reconfirmation_count >= RECONFIRM_TO_VERIFIED:
        return "verified"
    return current_tier


def maybe_demote_tier(
    current_tier: WikiTier,
    decay_score: float,
) -> WikiTier:
    """Decide tier demotion based on decay score.

    Per 07-wiki_spec.md § Decay rules:
      [0.7, 0.9) → verified → provisional
      [0.9, ∞)   → archive (any tier; golden NOT demoted by decay)
    """
    if current_tier == "golden":
        return current_tier
    if decay_score >= DECAY_ARCHIVE_THRESHOLD:
        return "archive"
    if (
        decay_score >= DECAY_DEMOTE_THRESHOLD
        and current_tier == "verified"
    ):
        return "provisional"
    return current_tier


__all__ = [
    "DECAY_ARCHIVE_THRESHOLD",
    "DECAY_DEMOTE_THRESHOLD",
    "PromotionDecision",
    "PromotionGate",
    "RECONFIRM_TO_VERIFIED",
    "WikiTier",
    "evaluate_promotion_gate",
    "maybe_demote_tier",
    "maybe_promote_tier",
]
