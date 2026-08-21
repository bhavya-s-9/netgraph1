"""Outbound SIEM feed — Splunk Enterprise Security style.

Round-5 acceptance (Phase 5, criterion 5.3):
  Without an outbound SIEM feed our audit trail is invisible to the rest
  of corp security. Every AuditRecord we append also gets shipped to the
  configured SIEM sink (in v2: an in-memory log; in v3: HEC / SC4S).

The feed emits one CIM-shaped event per record so Splunk's data models
work out of the box:
  - `cim_action`     = change / read
  - `cim_user`       = operator_handle (PSEUDONYMISED — SIEM never sees raw)
  - `cim_object`     = the event key (e.g. napi_write.push.succeeded)
  - `cim_object_id`  = a deterministic id pulled from payload when present
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from src.audit.chain import AuditRecord


@dataclass(frozen=True, slots=True)
class SiemEvent:
    seq: int
    sent_at: datetime
    cim_action: str
    cim_user: str
    cim_object: str
    cim_object_id: str | None
    tenant_id: str
    payload: dict[str, Any]


SiemSink = Callable[[SiemEvent], None]


def _cim_event_for(rec: AuditRecord) -> SiemEvent:
    return SiemEvent(
        seq=rec.seq,
        sent_at=datetime.now(UTC),
        cim_action=rec.category,
        cim_user=rec.operator_handle,
        cim_object=rec.event,
        cim_object_id=_object_id(rec),
        tenant_id=rec.tenant_id,
        payload=rec.payload,
    )


def _object_id(rec: AuditRecord) -> str | None:
    """Pick a stable object id from the record payload for CIM correlation."""
    p = rec.payload or {}
    for k in ("push_id", "change_id", "response_id", "proof_hash"):
        v = p.get(k)
        if isinstance(v, str) and v:
            return v
    return None


@dataclass
class SiemFeed:
    _sinks: list[tuple[str, SiemSink]] = field(default_factory=list)
    _log: list[SiemEvent] = field(default_factory=list)

    def subscribe(self, sink_id: str, sink: SiemSink) -> None:
        self._sinks = [(s, x) for (s, x) in self._sinks if s != sink_id]
        self._sinks.append((sink_id, sink))

    def emit(self, rec: AuditRecord) -> SiemEvent:
        evt = _cim_event_for(rec)
        self._log.append(evt)
        for _sid, sink in self._sinks:
            try:
                sink(evt)
            except Exception:  # noqa: BLE001 — SIEM should never crash audit
                continue
        return evt

    def log(self) -> list[SiemEvent]:
        return list(self._log)

    def reset(self) -> None:
        self._sinks.clear()
        self._log.clear()


_FEED = SiemFeed()


def siem_feed() -> SiemFeed:
    return _FEED
