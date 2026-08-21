"""Per-service health state — the writer the prober updates.

State machine (Round-5 + post-audit):

  Detection:  3-strike × 60s cadence ≥ 180s minimum
  Hold-down:  15 min standard / 30 min for real-time + critical-data classes
  Statuses:   UNKNOWN → HEALTHY ⇄ DEGRADED ⇄ DOWN ⇄ FLAPPING ⇄ MAINTENANCE

Multi-vantage merge:
  all-green                   → +1 consecutive_green, eventually HEALTHY (post hold-down)
  all-red                     → +1 consecutive_red, eventually DOWN
  mixed across vantages       → DEGRADED + per-vantage suspect tracking
  any-yellow alone            → DEGRADED + last_bad_probe_at touched
  any "maintenance" verdict   → MAINTENANCE (#23)

Audit gap #19 — flap rule. If a service alternates between green and bad
verdicts more than `FLAP_THRESHOLD_CHANGES` times in `FLAP_WINDOW_MINUTES`,
it is marked FLAPPING (a sticky state requiring manual or N-cadence-clean
clear). This prevents the "stuck DEGRADED forever" pathology where the
hold-down clock resets indefinitely.

Audit gap #20 — vantage consensus. When verdicts split across vantages, we
track per-vantage running counts and flag the vantage with the most
disagreement as `vantage_suspect`. Agents can see "your probe from X says
red but everyone else says green" and judge whether the service or the
probe path is broken.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

ServiceStatus = Literal[
    "UNKNOWN", "HEALTHY", "DEGRADED", "DOWN", "FLAPPING", "MAINTENANCE"
]
ProbeVerdict = Literal["green", "yellow", "red", "maintenance"]

THREE_STRIKE = 3
DEFAULT_HOLDDOWN_MINUTES = 15
RT_HOLDDOWN_MINUTES = 30
RT_CLASSES = frozenset(
    {"real_time", "critical_data", "business_talk_voice", "cloud_connect_premium"}
)

FLAP_WINDOW_MINUTES = 15
FLAP_THRESHOLD_CHANGES = 6   # ≥6 swings in 15 min → FLAPPING
FLAP_CLEAR_CONSECUTIVE_GREEN = 5

BAD_VERDICTS = frozenset({"red", "yellow"})

# Service classes that are sensitive enough to fire `service.sla_at_risk`
# the moment they go into DEGRADED — the SLA burn budget shrinks fast.
SLA_RISK_CLASSES = frozenset({
    "real_time", "critical_data", "business_talk_voice",
    "cloud_connect_premium",
})


def _fire_status_transition_webhook(
    *,
    service: ServiceHealth,
    prev: ServiceStatus,
    new: ServiceStatus,
    now: datetime,
) -> None:
    """Bridge Phase-5 audit #2: every service-health transition emits the
    matching webhook event. Production code (the prober) now calls
    `emit_service_degraded` etc indirectly via this hook, so the deliver-
    then-receive loop actually runs."""
    # Local import — webhooks module imports from twin.store; bouncing
    # via lazy import avoids a circular at module load.
    from src.twin.outbound.ep_webhooks import (
        emit_service_degraded,
        emit_service_restored,
        emit_sla_at_risk,
    )
    bad = {"DEGRADED", "DOWN", "FLAPPING"}
    healthy = {"HEALTHY"}
    # Fire degraded on ANY non-bad → bad transition (UNKNOWN → DEGRADED is
    # the first signal of a freshly-bad service and matters to the EP team).
    if prev not in bad and new in bad:
        emit_service_degraded(
            service_id=service.service_id,
            customer_id=_lookup_customer_id(service.service_id),
            verdict=str(service.last_verdict or "red"),
            affected_links=[],
            detected_at=now.isoformat(),
        )
        if service.service_class in SLA_RISK_CLASSES:
            emit_sla_at_risk(
                service_id=service.service_id,
                customer_id=_lookup_customer_id(service.service_id),
                sla_metric="availability_pct_monthly",
                current_value=99.0,  # placeholder — wired from SLA engine in v3
                threshold_value=99.95,
                projected_breach_eta=(now + timedelta(hours=4)).isoformat(),
            )
    if prev in bad and new in healthy:
        duration_seconds = 0
        if service.last_status_change_at is not None:
            duration_seconds = max(
                0, int((now - service.last_status_change_at).total_seconds()),
            )
        emit_service_restored(
            service_id=service.service_id,
            customer_id=_lookup_customer_id(service.service_id),
            restored_at=now.isoformat(),
            duration_seconds=duration_seconds,
        )


def _lookup_customer_id(service_id: str) -> str:
    """Best-effort customer_id resolution from the BSS manifest. Returns
    empty string if the manifest isn't bootstrapped — webhooks still fire
    so consumers see the event."""
    try:
        from src.agents.postsales.service_lookup import get_service
        s = get_service(service_id)
        return s.customer_id if s else ""
    except Exception:  # noqa: BLE001 — webhook must not crash the prober
        return ""


def hold_down_minutes_for(service_class: str) -> int:
    return RT_HOLDDOWN_MINUTES if service_class in RT_CLASSES else DEFAULT_HOLDDOWN_MINUTES


@dataclass
class _VantageScore:
    green: int = 0
    bad: int = 0

    def record(self, verdict: ProbeVerdict) -> None:
        if verdict == "green":
            self.green += 1
        elif verdict in BAD_VERDICTS:
            self.bad += 1

    @property
    def disagreement(self) -> int:
        return min(self.green, self.bad)


@dataclass
class ServiceHealth:
    service_id: str
    service_class: str
    tenant_id: str = "default"
    status: ServiceStatus = "UNKNOWN"
    consecutive_green: int = 0
    consecutive_red: int = 0
    last_probe_at: datetime | None = None
    last_status_change_at: datetime | None = None
    last_bad_probe_at: datetime | None = None
    hold_down_until: datetime | None = None
    last_verdict: ProbeVerdict | None = None
    last_vantage_results: dict[str, ProbeVerdict] = field(default_factory=dict)

    # Audit gap #19 — flap tracking.
    _verdict_history: deque[tuple[datetime, ProbeVerdict]] = field(
        default_factory=lambda: deque(maxlen=64)
    )
    flap_alternations_in_window: int = 0

    # Audit gap #20 — per-vantage tracking.
    vantage_scores: dict[str, _VantageScore] = field(default_factory=dict)
    vantage_suspect: str | None = None

    def _holddown_target(self) -> datetime | None:
        if self.last_bad_probe_at is None:
            return None
        return self.last_bad_probe_at + timedelta(
            minutes=hold_down_minutes_for(self.service_class)
        )

    def is_in_hold_down(self, now: datetime) -> bool:
        target = self._holddown_target()
        return target is not None and now < target

    def _set_status(self, new_status: ServiceStatus, now: datetime) -> None:
        if self.status != new_status:
            prev_status = self.status
            self.last_status_change_at = now
            self.status = new_status
            _fire_status_transition_webhook(
                service=self, prev=prev_status, new=new_status, now=now,
            )
        else:
            self.status = new_status

    def _update_flap(self, now: datetime, merged_verdict: ProbeVerdict) -> None:
        # Trim history to the flap window.
        cutoff = now - timedelta(minutes=FLAP_WINDOW_MINUTES)
        while self._verdict_history and self._verdict_history[0][0] < cutoff:
            self._verdict_history.popleft()
        self._verdict_history.append((now, merged_verdict))
        # Count alternations: number of transitions between {green} and {bad}
        # within the window.
        alternations = 0
        prev_kind: str | None = None
        for _, v in self._verdict_history:
            kind = (
                "green" if v == "green" else "bad" if v in BAD_VERDICTS else "neutral"
            )
            if kind == "neutral":
                continue
            if prev_kind not in (None, "neutral", kind):
                alternations += 1
            prev_kind = kind
        self.flap_alternations_in_window = alternations

    def _update_vantages(self, vantage_results: dict[str, ProbeVerdict]) -> None:
        for vantage, verdict in vantage_results.items():
            score = self.vantage_scores.setdefault(vantage, _VantageScore())
            score.record(verdict)
        if len(self.vantage_scores) < 2:
            self.vantage_suspect = None
            return
        # Compare each vantage's bad-rate to the average across vantages; the
        # one furthest from the average is the suspect (its path either
        # carries a fault others don't see, or it sees fine where others see
        # broken — both worth investigating).
        rates: list[tuple[str, float, int]] = []
        for v, s in self.vantage_scores.items():
            total = s.green + s.bad
            rate = s.bad / total if total else 0.0
            rates.append((v, rate, s.bad))
        avg = sum(r[1] for r in rates) / len(rates)
        # Tie-break: more bad-reports wins (alarm-noisy vantage gets first look).
        suspect = max(rates, key=lambda r: (abs(r[1] - avg), r[2]))
        # Only flag when the deviation is meaningful.
        self.vantage_suspect = suspect[0] if abs(suspect[1] - avg) > 0.1 else None

    def apply_probe_results(  # noqa: PLR0912, PLR0915 — state machine is inherently branchy
        self,
        vantage_results: dict[str, ProbeVerdict],
        *,
        now: datetime | None = None,
    ) -> None:
        moment = now or datetime.now(UTC)
        self.last_probe_at = moment
        self.last_vantage_results = dict(vantage_results)
        if not vantage_results:
            return

        verdicts = set(vantage_results.values())

        # Audit gap #23 — maintenance overrides everything.
        if "maintenance" in verdicts:
            self.last_verdict = "maintenance"
            self._set_status("MAINTENANCE", moment)
            self._update_flap(moment, "maintenance")
            self._update_vantages(vantage_results)
            # Maintenance pauses the bad-probe clock and the flap counter
            # rolls forward without flipping us into FLAPPING.
            return

        all_green = verdicts == {"green"}
        all_red = verdicts == {"red"}
        merged: ProbeVerdict = (
            "green" if all_green else "red" if all_red else "yellow"
        )

        self._update_vantages(vantage_results)
        self._update_flap(moment, merged)

        # Audit gap #19 — flap detection short-circuits everything else.
        if (
            self.status != "FLAPPING"
            and self.flap_alternations_in_window >= FLAP_THRESHOLD_CHANGES
        ):
            self._set_status("FLAPPING", moment)

        # Coming out of FLAPPING requires N clean green cadences.
        if self.status == "FLAPPING":
            if all_green:
                self.consecutive_green += 1
                self.consecutive_red = 0
                self.last_verdict = "green"
                if self.consecutive_green >= FLAP_CLEAR_CONSECUTIVE_GREEN:
                    self.flap_alternations_in_window = 0
                    self._verdict_history.clear()
                    self._set_status("HEALTHY", moment)
            else:
                self.consecutive_green = 0
                self.consecutive_red = 0
                self.last_verdict = merged
                if merged in BAD_VERDICTS:
                    self.last_bad_probe_at = moment
            return

        if all_green:
            self.consecutive_green += 1
            self.consecutive_red = 0
            self.last_verdict = "green"
            target = self._holddown_target()
            self.hold_down_until = target
            if self.consecutive_green >= THREE_STRIKE and not self.is_in_hold_down(moment):
                self._set_status("HEALTHY", moment)
                self.hold_down_until = None
        elif all_red:
            self.consecutive_red += 1
            self.consecutive_green = 0
            self.last_verdict = "red"
            self.last_bad_probe_at = moment
            if self.consecutive_red >= THREE_STRIKE:
                self._set_status("DOWN", moment)
        else:
            self.consecutive_green = 0
            self.consecutive_red = 0
            self.last_verdict = "yellow"
            self.last_bad_probe_at = moment
            self._set_status("DEGRADED", moment)


@dataclass
class ServiceHealthStore:
    _services: dict[tuple[str, str], ServiceHealth] = field(default_factory=dict)

    def register(
        self,
        service_id: str,
        service_class: str,
        *,
        tenant_id: str = "default",
    ) -> ServiceHealth:
        key = (tenant_id, service_id)
        if key not in self._services:
            self._services[key] = ServiceHealth(
                service_id=service_id,
                service_class=service_class,
                tenant_id=tenant_id,
            )
        return self._services[key]

    def get(
        self, service_id: str, *, tenant_id: str = "default"
    ) -> ServiceHealth | None:
        return self._services.get((tenant_id, service_id))

    def all(self, *, tenant_id: str | None = None) -> list[ServiceHealth]:
        if tenant_id is None:
            return list(self._services.values())
        return [s for (t, _), s in self._services.items() if t == tenant_id]

    def count_by_status(
        self, *, tenant_id: str | None = None
    ) -> dict[ServiceStatus, int]:
        out: dict[ServiceStatus, int] = {
            "UNKNOWN": 0,
            "HEALTHY": 0,
            "DEGRADED": 0,
            "DOWN": 0,
            "FLAPPING": 0,
            "MAINTENANCE": 0,
        }
        for (t, _), s in self._services.items():
            if tenant_id is None or t == tenant_id:
                out[s.status] += 1
        return out

    def reset(self) -> None:
        self._services.clear()


_STORE = ServiceHealthStore()


def store() -> ServiceHealthStore:
    return _STORE
