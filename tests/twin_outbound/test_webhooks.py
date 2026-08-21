"""Outbound webhook contract — 5 events, HMAC, key rotation, dual-key window."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from src.twin.outbound.ep_webhooks import (
    KNOWN_EVENTS,
    emit_maintenance_starting,
    emit_mitigation_proposed,
    emit_service_degraded,
    emit_service_restored,
    emit_sla_at_risk,
    emitter,
)
from src.twin.outbound.hmac_keys import HmacKeyRing, keyring, sign, verify
from src.twin.outbound.sink import SimEpSink


@pytest.fixture(autouse=True)
def _reset() -> None:
    emitter().reset()
    keyring().reset()


def test_known_events_are_the_five_required() -> None:
    assert frozenset({
        "service.degraded",
        "service.restored",
        "service.sla_at_risk",
        "service.maintenance_starting",
        "service.mitigation_proposed_pending_approval",
    }) == KNOWN_EVENTS


def test_emit_unknown_event_raises() -> None:
    with pytest.raises(ValueError):
        emitter().emit("service.brand_new", {})  # type: ignore[arg-type]


def test_emit_delivers_to_every_subscriber() -> None:
    received: list[tuple[str, dict, str]] = []

    def sub(event, payload, sig):
        received.append((event, payload, sig))
        return True, None

    emitter().subscribe("test-sink", sub)
    deliveries = emit_service_degraded(
        service_id="svc-1", customer_id="cust-1", verdict="degraded",
        affected_links=["L-1"], detected_at="2026-06-15T12:00:00Z",
    )
    assert len(deliveries) == 1
    assert deliveries[0].subscriber_id == "test-sink"
    assert deliveries[0].accepted is True
    assert received[0][0] == "service.degraded"


def test_hmac_signature_verifies_against_active_key() -> None:
    sink = SimEpSink(ring=keyring())
    emitter().subscribe("sink-a", sink.deliver)
    deliveries = emit_service_restored(
        service_id="svc-1", customer_id="cust-1",
        restored_at="2026-06-15T12:00:00Z", duration_seconds=180,
    )
    receipt = sink.receipts()[0]
    assert deliveries[0].accepted is True
    assert receipt.verified is True


def test_dual_key_window_accepts_both_old_and_new() -> None:
    """Rotation creates a pending key — both keys verify during the
    overlap window (Round-5 5.1: dual-key window during rotation)."""
    ring = HmacKeyRing(dual_key_window=timedelta(hours=1))
    ring.bootstrap()
    old_key = ring.signing_key()
    body = b'{"event_type":"service.restored"}'
    old_sig = sign(body, old_key)
    new_key, _ = ring.rotate()
    new_sig = sign(body, new_key)

    # New signature verifies (active).
    assert verify(body, f"kid={new_key.key_id}; sig={new_sig}", ring) is True
    # Old signature ALSO verifies during the dual-key window (pending).
    assert verify(body, f"kid={old_key.key_id}; sig={old_sig}", ring) is True


def test_dual_key_window_expires() -> None:
    """After the overlap window the old key is retired and stops verifying."""
    ring = HmacKeyRing(dual_key_window=timedelta(seconds=0.05))
    ring.bootstrap()
    old_key = ring.signing_key()
    body = b'{"event_type":"service.restored"}'
    old_sig = sign(body, old_key)
    ring.rotate()
    # Wait past the dual-key window.
    import time as _t
    _t.sleep(0.2)
    # Old kid no longer in verify_keys.
    assert verify(body, f"kid={old_key.key_id}; sig={old_sig}", ring) is False


def test_signature_header_malformed_rejected() -> None:
    ring = HmacKeyRing()
    ring.bootstrap()
    body = b'{}'
    assert verify(body, "no-equals-or-semicolons", ring) is False
    assert verify(body, "kid=xxx", ring) is False
    assert verify(body, "kid=xxx; sig=wrong-hex", ring) is False


def test_all_five_helpers_emit_correct_event_type() -> None:
    received_types: list[str] = []

    def sub(event, _payload, _sig):
        received_types.append(event)
        return True, None

    emitter().subscribe("type-tracker", sub)
    emit_service_degraded(
        service_id="s", customer_id="c", verdict="degraded",
        affected_links=[], detected_at="2026-06-15T12:00:00Z",
    )
    emit_service_restored(
        service_id="s", customer_id="c",
        restored_at="2026-06-15T12:00:00Z", duration_seconds=60,
    )
    emit_sla_at_risk(
        service_id="s", customer_id="c", sla_metric="availability",
        current_value=99.99, threshold_value=99.95,
        projected_breach_eta="2026-06-15T12:30:00Z",
    )
    emit_maintenance_starting(
        window_id="mw-1", starts_at="2026-06-15T13:00:00Z",
        affected_devices=["PAR-P-01"], affected_services=["svc-X"],
        notification_lead_minutes=60,
    )
    emit_mitigation_proposed(
        service_id="s", customer_id="c", change_id="CHG-1",
        intent_kind="path_swap", summary="swap path",
        proposed_at="2026-06-15T12:00:00Z",
    )
    assert sorted(received_types) == sorted(KNOWN_EVENTS)


def test_payload_includes_event_id_and_emitted_at() -> None:
    captured: dict = {}

    def sub(_event, payload, _sig):
        captured.update(payload)
        return True, None

    emitter().subscribe("sink", sub)
    emit_service_degraded(
        service_id="s", customer_id="c", verdict="degraded",
        affected_links=[], detected_at="2026-06-15T12:00:00Z",
    )
    assert "event_id" in captured
    assert "emitted_at" in captured


def test_sink_rejects_tampered_payload() -> None:
    sink = SimEpSink(ring=keyring())
    emitter().subscribe("sink", sink.deliver)
    deliveries = emit_service_restored(
        service_id="s", customer_id="c",
        restored_at="2026-06-15T12:00:00Z", duration_seconds=60,
    )
    assert deliveries[0].accepted is True
    receipt = sink.receipts()[0]
    # Re-encode a TAMPERED payload + the original signature → verify fails.
    tampered = {**receipt.payload, "service_id": "svc-attacker"}
    body = json.dumps(tampered, sort_keys=True).encode("utf-8")
    assert verify(body, receipt.signature_header, keyring()) is False
