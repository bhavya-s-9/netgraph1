"""Shared types for the Ingest pipeline.

Per `docs_netgraph/02-fault_catalogue_spec.md`, `04-data_model.md`, and
`03-transport_contracts.md`. The internal flow:

    raw frame  →  Normalizer  →  NormalizedAlarm  →  Dedup  →  Correlator
                                                              ↓
                                                       Situation state-machine
                                                              ↓
                                                       Postgres + WS + Twin sync

`NormalizedAlarm` carries everything the correlator + dedup need without
forcing them to look at the wire format.

`ClusterKey` is the grouping handle used by the correlator. Per the NetAI
graph-proximity approach + Iter 3 decision #2: cluster = same device OR
within 2 graph hops (site boundary dropped).
"""

from __future__ import annotations

import uuid as _uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

Severity = Literal["critical", "high", "medium", "low"]
SituationStatus = Literal[
    "NEW", "ENRICHING", "PROMOTED",
    "AWAITING_APPROVAL", "APPROVED", "EXECUTING",
    "CLOSED", "ESCALATED", "REOPENED",
]
SourceProtocol = Literal["syslog", "snmp", "gnmi", "telemetry"]


@dataclass(slots=True)
class NormalizedAlarm:
    """Vendor-neutral alarm produced by a normalizer.

    Maps 1:1 onto the TMF-642 `Alarm` envelope when persisted to
    `raw_alarms.raw_payload`; the flat fields below are mirrored back into
    the `v_alarms` view in Postgres.
    """

    alarm_id: str
    device: str
    alarm_type: str
    severity: Severity
    primacy: int
    detected_at: datetime
    interface: str | None = None
    source_protocol: SourceProtocol = "syslog"
    source_system_id: str = "sim"
    probable_cause: str | None = None
    raw_payload: dict[str, Any] = field(default_factory=dict)
    tenant_id: str = "00000000-0000-0000-0000-000000000001"

    @classmethod
    def new(
        cls,
        *,
        device: str,
        alarm_type: str,
        severity: Severity,
        primacy: int,
        interface: str | None = None,
        source_protocol: SourceProtocol = "syslog",
        probable_cause: str | None = None,
        raw_payload: dict[str, Any] | None = None,
        tenant_id: str | None = None,
        detected_at: datetime | None = None,
    ) -> NormalizedAlarm:
        return cls(
            alarm_id=f"alarm_{_uuid.uuid4().hex[:12]}",
            device=device,
            alarm_type=alarm_type,
            severity=severity,
            primacy=primacy,
            detected_at=detected_at or datetime.now(tz=UTC),
            interface=interface,
            source_protocol=source_protocol,
            probable_cause=probable_cause,
            raw_payload=dict(raw_payload or {}),
            tenant_id=tenant_id or "00000000-0000-0000-0000-000000000001",
        )

    @property
    def dedup_key(self) -> tuple[str, str, str]:
        """Per `06-algorithm_notes.md` § Dedup."""
        return (self.device, self.alarm_type, self.interface or "*")


@dataclass(slots=True)
class Situation:
    """In-flight or persisted incident cluster."""

    situation_id: str
    status: SituationStatus
    severity: Severity
    headline_alarm: str
    primary_device: str
    primary_interface: str | None
    detected_at: datetime
    promoted_at: datetime | None = None
    closed_at: datetime | None = None
    alarm_count: int = 0
    affected_layer: str | None = None
    confidence: Literal["HIGH", "MEDIUM", "LOW"] | None = None
    verdict: str | None = None
    evidence: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    promotion_history: list[dict[str, Any]] = field(default_factory=list)
    recovered_alarm_types: list[str] = field(default_factory=list)
    tenant_id: str = "00000000-0000-0000-0000-000000000001"
    member_alarm_ids: list[str] = field(default_factory=list)

    @classmethod
    def new(
        cls,
        *,
        alarm: NormalizedAlarm,
        cluster_key: ClusterKey,
    ) -> Situation:
        sit_id = f"sit_{_uuid.uuid4().hex[:12]}"
        return cls(
            situation_id=sit_id,
            status="NEW",
            severity=alarm.severity,
            headline_alarm=alarm.alarm_type,
            primary_device=alarm.device,
            primary_interface=alarm.interface,
            detected_at=alarm.detected_at,
            alarm_count=1,
            evidence=[_alarm_evidence(alarm)],
            metadata={"cluster_key": cluster_key.to_dict()},
            tenant_id=alarm.tenant_id,
            member_alarm_ids=[alarm.alarm_id],
        )


def _alarm_evidence(alarm: NormalizedAlarm) -> dict[str, Any]:
    return {
        "alarm_id": alarm.alarm_id,
        "alarm_type": alarm.alarm_type,
        "primacy": alarm.primacy,
        "device": alarm.device,
        "interface": alarm.interface,
        "detected_at": alarm.detected_at.isoformat(),
        "source_protocol": alarm.source_protocol,
    }


@dataclass(frozen=True, slots=True)
class ClusterKey:
    """Identity of a correlation cluster.

    NetoAI-style: graph proximity, no site requirement. Two alarms share a
    cluster when they hit the same device OR live on devices within
    `CLUSTER_HOP_DEPTH` graph hops of each other within
    `CLUSTER_TIME_WINDOW_SEC`. The key carries the cluster's anchor device
    (the one with the highest primacy alarm at cluster-creation time).
    """

    anchor_device: str
    tenant_id: str

    def to_dict(self) -> dict[str, str]:
        return {"anchor_device": self.anchor_device, "tenant_id": self.tenant_id}


CLUSTER_HOP_DEPTH: int = 2
CLUSTER_TIME_WINDOW_SEC: int = 60


__all__ = [
    "CLUSTER_HOP_DEPTH",
    "CLUSTER_TIME_WINDOW_SEC",
    "ClusterKey",
    "NormalizedAlarm",
    "Severity",
    "Situation",
    "SituationStatus",
    "SourceProtocol",
]
