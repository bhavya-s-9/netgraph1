"""Outbound webhooks to EP — 5 events, HMAC-signed, rotated key ring.

Round-5 acceptance (5.1):
  1. service.degraded                            (health probe drops below GREEN, excl. maintenance)
  2. service.restored                            (stable GREEN ≥3 min after a degradation)
  3. service.sla_at_risk                         (budget-burn pre-warning before breach)
  4. service.maintenance_starting                (advance customer notification)
  5. service.mitigation_proposed_pending_approval
                                                 (EP can prep customer comms before action)

Each emit:
  - composes a JSON payload
  - signs with the active HMAC key
  - delivers to every registered subscriber (sim sinks in v2, real
    customer endpoints in v3)
  - records the receipt in the sink so /audit can verify it
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from src.twin.outbound.hmac_keys import HmacKeyRing, keyring, sign

EventType = Literal[
    "service.degraded",
    "service.restored",
    "service.sla_at_risk",
    "service.maintenance_starting",
    "service.mitigation_proposed_pending_approval",
]

KNOWN_EVENTS: frozenset[EventType] = frozenset({
    "service.degraded",
    "service.restored",
    "service.sla_at_risk",
    "service.maintenance_starting",
    "service.mitigation_proposed_pending_approval",
})


@dataclass(frozen=True, slots=True)
class WebhookDelivery:
    delivery_id: str
    event_type: EventType
    payload: dict[str, Any]
    signature_header: str
    sent_at: datetime
    subscriber_id: str
    accepted: bool
    response_detail: str | None = None


# Delivery callable shape — subscribers register one of these. Tests register
# an in-memory sink; v3 swap-in is `httpx.post(url, json=..., headers=...)`.
DeliverFn = Callable[[EventType, dict[str, Any], str], tuple[bool, str | None]]


@dataclass
class WebhookEmitter:
    ring: HmacKeyRing = field(default_factory=keyring)
    _subscribers: list[tuple[str, DeliverFn]] = field(default_factory=list)
    _deliveries: list[WebhookDelivery] = field(default_factory=list)

    def subscribe(self, subscriber_id: str, deliver: DeliverFn) -> None:
        # Replace any existing subscriber with the same id so tests / config
        # reloads don't accumulate duplicates.
        self._subscribers = [(s, d) for (s, d) in self._subscribers if s != subscriber_id]
        self._subscribers.append((subscriber_id, deliver))

    def unsubscribe(self, subscriber_id: str) -> None:
        self._subscribers = [(s, d) for (s, d) in self._subscribers if s != subscriber_id]

    def emit(self, event_type: EventType, payload: dict[str, Any]) -> list[WebhookDelivery]:
        if event_type not in KNOWN_EVENTS:
            raise ValueError(f"unknown event_type {event_type!r}")
        full_payload = {
            "event_id": str(uuid.uuid4()),
            "event_type": event_type,
            "emitted_at": datetime.now(UTC).isoformat(),
            **payload,
        }
        body = json.dumps(full_payload, sort_keys=True).encode("utf-8")
        key = self.ring.signing_key()
        sig = sign(body, key)
        header = f"kid={key.key_id}; sig={sig}"
        results: list[WebhookDelivery] = []
        for sub_id, deliver in self._subscribers:
            accepted, detail = deliver(event_type, full_payload, header)
            rec = WebhookDelivery(
                delivery_id=str(uuid.uuid4()),
                event_type=event_type,
                payload=full_payload,
                signature_header=header,
                sent_at=datetime.now(UTC),
                subscriber_id=sub_id,
                accepted=accepted,
                response_detail=detail,
            )
            self._deliveries.append(rec)
            results.append(rec)
        return results

    def deliveries(
        self, *, event_type: EventType | None = None,
        subscriber_id: str | None = None,
    ) -> list[WebhookDelivery]:
        out = list(self._deliveries)
        if event_type is not None:
            out = [d for d in out if d.event_type == event_type]
        if subscriber_id is not None:
            out = [d for d in out if d.subscriber_id == subscriber_id]
        return out

    def reset(self) -> None:
        self._subscribers.clear()
        self._deliveries.clear()


_EMITTER = WebhookEmitter()


def emitter() -> WebhookEmitter:
    return _EMITTER


# ───────────────────────────── typed event helpers ────────────────────────────


def emit_service_degraded(
    *, service_id: str, customer_id: str, verdict: str,
    affected_links: list[str], detected_at: str,
) -> list[WebhookDelivery]:
    return emitter().emit("service.degraded", {
        "service_id": service_id, "customer_id": customer_id,
        "verdict": verdict, "affected_links": affected_links,
        "detected_at": detected_at,
    })


def emit_service_restored(
    *, service_id: str, customer_id: str, restored_at: str,
    duration_seconds: int,
) -> list[WebhookDelivery]:
    return emitter().emit("service.restored", {
        "service_id": service_id, "customer_id": customer_id,
        "restored_at": restored_at, "duration_seconds": duration_seconds,
    })


def emit_sla_at_risk(
    *, service_id: str, customer_id: str, sla_metric: str,
    current_value: float, threshold_value: float, projected_breach_eta: str,
) -> list[WebhookDelivery]:
    return emitter().emit("service.sla_at_risk", {
        "service_id": service_id, "customer_id": customer_id,
        "sla_metric": sla_metric, "current_value": current_value,
        "threshold_value": threshold_value,
        "projected_breach_eta": projected_breach_eta,
    })


def emit_maintenance_starting(
    *, window_id: str, starts_at: str, affected_devices: list[str],
    affected_services: list[str], notification_lead_minutes: int,
) -> list[WebhookDelivery]:
    return emitter().emit("service.maintenance_starting", {
        "window_id": window_id, "starts_at": starts_at,
        "affected_devices": affected_devices,
        "affected_services": affected_services,
        "notification_lead_minutes": notification_lead_minutes,
    })


def emit_mitigation_proposed(
    *, service_id: str, customer_id: str, change_id: str,
    intent_kind: str, summary: str, proposed_at: str,
) -> list[WebhookDelivery]:
    return emitter().emit("service.mitigation_proposed_pending_approval", {
        "service_id": service_id, "customer_id": customer_id,
        "change_id": change_id, "intent_kind": intent_kind,
        "summary": summary, "proposed_at": proposed_at,
    })
