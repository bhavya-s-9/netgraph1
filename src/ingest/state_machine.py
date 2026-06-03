"""Situation state machine — NEW → ENRICHING → PROMOTED → … → CLOSED.

Per `docs_netgraph/04-data_model.md` situations CHECK constraint.

Iter 3 ships the **threshold-based** auto-promote leg as a fail-safe so
the pipeline produces operator-visible Situations end-to-end even when
agents are down. Iter 6 (this iteration) adds the **agent-driven**
promote + HITL approval gate hooks on top of the same machine:

  NEW → ENRICHING                          (alarm correlator)
  ENRICHING → PROMOTED                     (agent confidence ≥ MEDIUM)
  PROMOTED → AWAITING_APPROVAL             (agent emitted a plan)
  AWAITING_APPROVAL → APPROVED             (operator HITL grant)
  AWAITING_APPROVAL → ESCALATED            (operator HITL deny)
  APPROVED → EXECUTING                     (NAPI executor pickup)
  EXECUTING → CLOSED                       (Twin reconverged)
  any → CLOSED                             (recovery alarm matches headline)

The threshold-based fail-safe (`_maybe_promote`) still fires when the
agent layer is down or unresponsive; agent-driven promotion takes
precedence when it lands first.

Close criteria: a fault clear flows in as `interface_up` / `bgp_established`
/ etc. (primacy 5) on the same device + interface; Situation transitions
to CLOSED.
"""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from typing import Final, Literal

from src.ingest.types import NormalizedAlarm, Situation, SituationStatus
from src.sim.scenarios.primacy import is_recovery

PROMOTE_PRIMACY_THRESHOLD: Final[int] = 50
PROMOTE_ALARM_COUNT_THRESHOLD: Final[int] = 3
PROMOTE_AGE_SEC: Final[int] = 10  # exit criterion: ≤ 10 s end-to-end
BACKFILL_WINDOW_SEC: Final[int] = 300  # ignore age-based promotion for replayed alarms

# Confidence levels the Troubleshooting Agent emits (per
# `docs_netgraph/06-confidence_numeric_scoring.md`). MEDIUM + HIGH gate
# the agent-driven promotion path; LOW routes to escalation per NF7.4.
AgentConfidence = Literal["HIGH", "MEDIUM", "LOW"]


class StateMachine:
    """Decides + records situation status transitions."""

    def __init__(self) -> None:
        self._lock = threading.RLock()

    def on_correlated(
        self,
        situation: Situation,
        alarm: NormalizedAlarm,
        *,
        is_new_cluster: bool,
    ) -> tuple[Situation, SituationStatus | None]:
        """Update situation status based on a correlated alarm.

        Returns (situation, transitioned_to_status_or_None). `None` means
        no state change for this alarm.
        """
        with self._lock:
            if is_new_cluster:
                situation.status = "NEW"
            transitioned: SituationStatus | None = None
            if is_recovery(alarm.alarm_type):
                transitioned = self._maybe_close(situation, alarm)
            else:
                transitioned = self._maybe_promote(situation, alarm)
            return situation, transitioned

    def _maybe_promote(
        self, situation: Situation, alarm: NormalizedAlarm
    ) -> SituationStatus | None:
        if situation.status in ("PROMOTED", "AWAITING_APPROVAL",
                                "APPROVED", "EXECUTING", "ESCALATED"):
            return None
        if situation.status == "CLOSED":
            # Fault re-emerged — reopen the situation.
            situation.status = "REOPENED"
            situation.closed_at = None
            situation.recovered_alarm_types.clear()
            situation.promotion_history.append({
                "ts": datetime.now(tz=UTC).isoformat(),
                "status": "REOPENED",
                "trigger": f"reopen:{alarm.alarm_type}",
            })
            return "REOPENED"
        primacy_ok = alarm.primacy >= PROMOTE_PRIMACY_THRESHOLD
        count_ok = situation.alarm_count >= PROMOTE_ALARM_COUNT_THRESHOLD
        # H22: use alarm event time, not situation.detected_at, so replayed
        # backfill alarms (>5min old) don't trigger age-based promotion.
        event_age_sec = (datetime.now(tz=UTC) - alarm.detected_at).total_seconds()
        age_ok = PROMOTE_AGE_SEC <= event_age_sec < BACKFILL_WINDOW_SEC
        if not (primacy_ok or count_ok or age_ok):
            if situation.status in ("NEW", "REOPENED"):
                situation.status = "ENRICHING"
                return "ENRICHING"
            return None
        situation.status = "PROMOTED"
        situation.promoted_at = datetime.now(tz=UTC)
        situation.promotion_history.append({
            "ts": situation.promoted_at.isoformat(),
            "status": "PROMOTED",
            "trigger": "primacy_threshold" if primacy_ok else (
                "alarm_count" if count_ok else "age"
            ),
        })
        return "PROMOTED"

    # ---- Iter 6 agent-driven transitions ----------------------------

    def on_agent_completed(
        self,
        situation: Situation,
        *,
        confidence: AgentConfidence,
        agent_name: str,
        run_id: str,
    ) -> SituationStatus | None:
        """Iter 6 agent-driven promotion. Called when an agent finishes its
        run on `situation`.

        - HIGH or MEDIUM → promote (NEW or ENRICHING → PROMOTED).
        - LOW → escalate (NF7.4 — never auto-execute on low confidence).
        - No transition if the situation is past PROMOTED already.
        """
        with self._lock:
            if situation.status in (
                "AWAITING_APPROVAL", "APPROVED", "EXECUTING", "CLOSED",
            ):
                return None
            now_iso = datetime.now(tz=UTC).isoformat()
            if confidence == "LOW":
                if situation.status == "ESCALATED":
                    return None
                situation.status = "ESCALATED"
                situation.promotion_history.append({
                    "ts": now_iso,
                    "status": "ESCALATED",
                    "trigger": f"agent:{agent_name}:low_confidence",
                    "run_id": run_id,
                })
                return "ESCALATED"
            # HIGH or MEDIUM → promote.
            if situation.status == "PROMOTED":
                return None
            situation.status = "PROMOTED"
            situation.promoted_at = datetime.now(tz=UTC)
            situation.promotion_history.append({
                "ts": now_iso,
                "status": "PROMOTED",
                "trigger": f"agent:{agent_name}:confidence={confidence}",
                "run_id": run_id,
            })
            return "PROMOTED"

    def on_plan_proposed(
        self,
        situation: Situation,
        *,
        plan_id: str,
        agent_name: str,
    ) -> SituationStatus | None:
        """A plan landed in `napi_plans` → request operator approval."""
        with self._lock:
            if situation.status not in ("PROMOTED",):
                return None
            situation.status = "AWAITING_APPROVAL"
            situation.promotion_history.append({
                "ts": datetime.now(tz=UTC).isoformat(),
                "status": "AWAITING_APPROVAL",
                "trigger": f"plan:{agent_name}",
                "plan_id": plan_id,
            })
            return "AWAITING_APPROVAL"

    def on_approval_granted(
        self,
        situation: Situation,
        *,
        plan_id: str,
        actor: str,
    ) -> SituationStatus | None:
        """Operator clicked Approve in the HITL banner."""
        with self._lock:
            if situation.status != "AWAITING_APPROVAL":
                return None
            situation.status = "APPROVED"
            situation.promotion_history.append({
                "ts": datetime.now(tz=UTC).isoformat(),
                "status": "APPROVED",
                "trigger": f"hitl:grant:{actor}",
                "plan_id": plan_id,
            })
            return "APPROVED"

    def on_approval_denied(
        self,
        situation: Situation,
        *,
        plan_id: str,
        actor: str,
        reason: str | None = None,
    ) -> SituationStatus | None:
        """Operator clicked Deny in the HITL banner — escalate to a human."""
        with self._lock:
            if situation.status != "AWAITING_APPROVAL":
                return None
            situation.status = "ESCALATED"
            situation.promotion_history.append({
                "ts": datetime.now(tz=UTC).isoformat(),
                "status": "ESCALATED",
                "trigger": f"hitl:deny:{actor}",
                "plan_id": plan_id,
                "reason": reason,
            })
            return "ESCALATED"

    def on_executing(
        self, situation: Situation, *, plan_id: str,
    ) -> SituationStatus | None:
        """NAPI executor picked the plan up — Situation enters EXECUTING."""
        with self._lock:
            if situation.status != "APPROVED":
                return None
            situation.status = "EXECUTING"
            situation.promotion_history.append({
                "ts": datetime.now(tz=UTC).isoformat(),
                "status": "EXECUTING",
                "trigger": "napi:executor",
                "plan_id": plan_id,
            })
            return "EXECUTING"

    # ---- close (unchanged from Iter 3) ------------------------------

    def _maybe_close(
        self, situation: Situation, alarm: NormalizedAlarm
    ) -> SituationStatus | None:
        if situation.status == "CLOSED":
            return None
        # Track the fault type this recovery clears, regardless of whether
        # it matches the headline (other member alarms need clearing too).
        fault_type = _RECOVERY_PAIRS.get(alarm.alarm_type)
        if fault_type and fault_type not in situation.recovered_alarm_types:
            situation.recovered_alarm_types.append(fault_type)
        # Only attempt close when the HEADLINE alarm is recovered.
        if not _recovery_matches_headline(situation.headline_alarm, alarm.alarm_type):
            return None
        # H24: require every fault alarm type in evidence to be recovered.
        fault_types_in_evidence = {
            e["alarm_type"] for e in situation.evidence
            if not is_recovery(e["alarm_type"])
        }
        unresolved = fault_types_in_evidence - set(situation.recovered_alarm_types)
        if unresolved:
            return None
        situation.status = "CLOSED"
        situation.closed_at = datetime.now(tz=UTC)
        situation.promotion_history.append({
            "ts": situation.closed_at.isoformat(),
            "status": "CLOSED",
            "trigger": f"recovery:{alarm.alarm_type}",
        })
        return "CLOSED"


_RECOVERY_PAIRS: Final[dict[str, str]] = {
    "interface_up":      "interface_down",
    "bgp_established":   "bgp_session_drop",
    "bgp_rpki_valid":    "bgp_rpki_invalid",
    "ospf_adjacency_up": "ospf_adjacency_loss",
    "isis_adjacency_up": "isis_adjacency_loss",
    "lsp_up":            "lsp_down",
    "psu_recovered":     "psu_fail",
    "fan_recovered":     "fan_fail",
    "thermal_normal":    "thermal_warn",
    "transceiver_recovered": "transceiver_low_power",
    "device_reachable":  "device_unreachable",
    "linecard_up":       "linecard_down",
    "service_restored":  "blackhole_detected",
    "mac_stable":        "mac_flapping",
    "route_normal":      "route_loop_detected",
}


def _recovery_matches_headline(headline: str, recovery: str) -> bool:
    # Limitation: if a situation's headline was updated mid-cluster (e.g. from
    # "interface_down" to "bgp_session_drop" by a later correlation step), the
    # original recovery pair check may miss the now-current headline. Handle
    # by ensuring headline is snapshotted at situation open time.
    return _RECOVERY_PAIRS.get(recovery) == headline


_MACHINE: StateMachine | None = None


def get_state_machine() -> StateMachine:
    global _MACHINE
    if _MACHINE is None:
        _MACHINE = StateMachine()
    return _MACHINE


def reset_state_machine() -> None:
    global _MACHINE
    _MACHINE = None


__all__ = [
    "AgentConfidence",
    "BACKFILL_WINDOW_SEC",
    "PROMOTE_AGE_SEC",
    "PROMOTE_ALARM_COUNT_THRESHOLD",
    "PROMOTE_PRIMACY_THRESHOLD",
    "StateMachine",
    "get_state_machine",
    "reset_state_machine",
]
