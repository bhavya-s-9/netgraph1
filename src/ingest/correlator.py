"""Primacy correlator with graph-proximity cluster scope.

Per `docs_netgraph/02-primacy_table.md`, `06-algorithm_notes.md` § Primacy
correlation, and Iter 3 decision #2 (graph-only, no same-site requirement).

Rules:
- Two alarms join the same cluster if same device OR within
  `CLUSTER_HOP_DEPTH` graph hops AND inside `CLUSTER_TIME_WINDOW_SEC`.
- Headline = highest primacy in the cluster, tie-break on earliest
  `detected_at`, then lex alarm_type.
- Whitelist preambles per `02-primacy_table.md` § Special cases:
  `transceiver_low_power` (primacy 95) yields headline to the next-highest
  on fiber_cut/transceiver_failure-class clusters.

Cluster lifetime is `CLUSTER_TIME_WINDOW_SEC` from the most recent member
alarm. After that the cluster is sealed and a fresh alarm starts a new one.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Final

from src.ingest.topology_view import get_topology_view
from src.ingest.types import (
    CLUSTER_HOP_DEPTH,
    CLUSTER_TIME_WINDOW_SEC,
    ClusterKey,
    NormalizedAlarm,
    Severity,
    Situation,
)
from src.sim.scenarios.primacy import PRIMACY_TABLE

# Whitelist per `02-primacy_table.md` § "transceiver_low_power vs interface_down".
WHITELIST_PREAMBLES: Final[dict[str, frozenset[str]]] = {
    "interface_down": frozenset({"transceiver_low_power"}),
}


@dataclass(slots=True)
class CorrelationResult:
    """Outcome of feeding one alarm into the correlator."""

    situation: Situation
    is_new_cluster: bool
    headline_changed: bool


@dataclass(slots=True)
class _ActiveCluster:
    situation: Situation
    last_alarm_at: datetime
    headline_primacy: int
    alarms: list[NormalizedAlarm] = field(default_factory=list)


def _elect_headline(alarms: list[NormalizedAlarm]) -> NormalizedAlarm:
    """Pick the headline alarm per primacy + tie-break rules."""
    candidates = list(alarms)
    # Apply same-device preamble whitelist: drop preamble alarms from the
    # headline race when the cluster already contains the post-fault alarm.
    types_in_cluster = {a.alarm_type for a in candidates}
    for parent, preambles in WHITELIST_PREAMBLES.items():
        if parent in types_in_cluster:
            candidates = [a for a in candidates if a.alarm_type not in preambles]
    if not candidates:
        candidates = list(alarms)
    candidates.sort(
        key=lambda a: (-a.primacy, a.detected_at, a.alarm_type)
    )
    return candidates[0]


class Correlator:
    """In-memory cluster engine."""

    def __init__(
        self,
        *,
        time_window_sec: int = CLUSTER_TIME_WINDOW_SEC,
        hop_depth: int = CLUSTER_HOP_DEPTH,
    ) -> None:
        self._window = timedelta(seconds=time_window_sec)
        self._depth = hop_depth
        self._lock = threading.RLock()
        # Index by anchor device for quick "is there an open cluster nearby?"
        self._clusters: dict[ClusterKey, _ActiveCluster] = {}

    def correlate(self, alarm: NormalizedAlarm) -> CorrelationResult:
        with self._lock:
            self._sweep_stale(alarm.detected_at)
            cluster = self._find_match(alarm)
            if cluster is None:
                return self._open_new(alarm)
            return self._add_to_cluster(cluster, alarm)

    def _find_match(self, alarm: NormalizedAlarm) -> _ActiveCluster | None:
        view = get_topology_view()
        candidates: list[tuple[int, datetime, str, _ActiveCluster]] = []
        for key, cluster in self._clusters.items():
            if cluster.situation.tenant_id != alarm.tenant_id:
                continue
            anchor = key.anchor_device
            if alarm.device == anchor:
                return cluster  # same-device: always the direct match
            if view.within_hops(anchor, alarm.device, depth=self._depth):
                # Collect for deterministic sort.
                candidates.append((
                    cluster.headline_primacy,
                    cluster.situation.detected_at,
                    anchor,
                    cluster,
                ))
        if not candidates:
            return None
        # H21: deterministic tie-break — highest primacy, then oldest cluster
        # (earliest detected_at), then lex anchor hostname.
        candidates.sort(key=lambda t: (-t[0], t[1], t[2]))
        return candidates[0][3]

    def _open_new(self, alarm: NormalizedAlarm) -> CorrelationResult:
        key = ClusterKey(anchor_device=alarm.device, tenant_id=alarm.tenant_id)
        situation = Situation.new(alarm=alarm, cluster_key=key)
        self._clusters[key] = _ActiveCluster(
            situation=situation,
            last_alarm_at=alarm.detected_at,
            headline_primacy=alarm.primacy,
            alarms=[alarm],
        )
        return CorrelationResult(situation=situation, is_new_cluster=True,
                                 headline_changed=False)

    def _add_to_cluster(
        self, cluster: _ActiveCluster, alarm: NormalizedAlarm
    ) -> CorrelationResult:
        cluster.alarms.append(alarm)
        cluster.last_alarm_at = alarm.detected_at
        cluster.situation.alarm_count += 1
        cluster.situation.member_alarm_ids.append(alarm.alarm_id)
        cluster.situation.evidence.append(_evidence(alarm))

        # Severity escalates monotonically toward "critical".
        cluster.situation.severity = _max_severity(
            cluster.situation.severity, alarm.severity
        )

        headline = _elect_headline(cluster.alarms)
        canonical_primacy = PRIMACY_TABLE.get(headline.alarm_type)
        if canonical_primacy is not None and canonical_primacy != headline.primacy:
            logger.bind(process="ingest").debug(
                "primacy mismatch: stored vs catalogue",
                alarm_type=headline.alarm_type,
                stored=headline.primacy,
                canonical=canonical_primacy,
            )
        new_primacy = canonical_primacy if canonical_primacy is not None else headline.primacy
        headline_changed = headline.alarm_type != cluster.situation.headline_alarm
        if headline_changed:
            cluster.situation.headline_alarm = headline.alarm_type
            cluster.situation.primary_device = headline.device
            cluster.situation.primary_interface = headline.interface
            cluster.situation.promotion_history.append({
                "ts": alarm.detected_at.isoformat(),
                "headline": headline.alarm_type,
                "trigger_alarm_id": alarm.alarm_id,
            })
            cluster.headline_primacy = new_primacy
        return CorrelationResult(
            situation=cluster.situation,
            is_new_cluster=False,
            headline_changed=headline_changed,
        )

    def _sweep_stale(self, now: datetime) -> None:
        stale = [
            key for key, cluster in self._clusters.items()
            if (now - cluster.last_alarm_at) > self._window
        ]
        for key in stale:
            self._clusters.pop(key, None)

    def open_clusters(self) -> int:
        return len(self._clusters)

    def reset(self) -> None:
        with self._lock:
            self._clusters.clear()


def _evidence(alarm: NormalizedAlarm) -> dict[str, object]:
    return {
        "alarm_id": alarm.alarm_id,
        "alarm_type": alarm.alarm_type,
        "primacy": alarm.primacy,
        "device": alarm.device,
        "interface": alarm.interface,
        "detected_at": alarm.detected_at.isoformat(),
        "source_protocol": alarm.source_protocol,
    }


_SEVERITY_RANK: dict[Severity, int] = {
    "low": 0, "medium": 1, "high": 2, "critical": 3,
}


def _max_severity(a: Severity, b: Severity) -> Severity:
    if _SEVERITY_RANK[b] > _SEVERITY_RANK[a]:
        return b
    return a


_CORRELATOR: Correlator | None = None


def get_correlator() -> Correlator:
    global _CORRELATOR
    if _CORRELATOR is None:
        _CORRELATOR = Correlator()
    return _CORRELATOR


def reset_correlator() -> None:
    global _CORRELATOR
    if _CORRELATOR is not None:
        _CORRELATOR.reset()
    _CORRELATOR = None


__all__ = [
    "Correlator",
    "CorrelationResult",
    "WHITELIST_PREAMBLES",
    "get_correlator",
    "reset_correlator",
]
