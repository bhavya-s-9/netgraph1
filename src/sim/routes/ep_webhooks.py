"""Sim EP webhook HTTP sink — receives all 5 Phase-5 event types and verifies
the HMAC against the active keyring before recording.

Phase 5 audit fixes:
  #13 — Only 2 of 5 routes existed. All 5 events now have receivers.
  #14 — HTTP route accepted any payload without HMAC verification. Now
        every receive call routes through the same `SimEpSink.deliver`
        as the in-process path, so the signature contract is enforced.

This is the HTTP-facing twin of `src.twin.outbound.sink.SimEpSink`. The
in-process emitter delivers directly via the callable contract; for
external integration tests + the Marie demo, this HTTP route is what a
real subscriber would look like in v3.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header

from src.twin.outbound.sink import sink as ep_sink

router = APIRouter(prefix="/sim/ep/webhooks", tags=["sim", "ep_webhooks"])


# All 5 event types — each routes through the same shared sink so HMAC verify
# + receipt logging are uniform.
_EVENT_PATHS: dict[str, str] = {
    "service-degraded": "service.degraded",
    "service-restored": "service.restored",
    "sla-at-risk": "service.sla_at_risk",
    "maintenance-starting": "service.maintenance_starting",
    "mitigation-proposed": "service.mitigation_proposed_pending_approval",
}


def _make_receiver(path_suffix: str, event_type: str):  # noqa: ANN202
    """Build a per-event POST handler that runs the payload through the
    shared SimEpSink (which does HMAC verify + receipt logging)."""

    async def receive(
        payload: dict[str, Any],
        x_netgraph_signature: str = Header(default=""),
    ) -> dict[str, Any]:
        accepted, detail = ep_sink().deliver(
            event_type=event_type,
            payload=payload,
            signature_header=x_netgraph_signature,
        )
        return {
            "event": event_type,
            "accepted": accepted,
            "detail": detail,
        }

    receive.__name__ = f"receive_{path_suffix.replace('-', '_')}"
    return receive


for _suffix, _evt in _EVENT_PATHS.items():
    router.add_api_route(
        f"/{_suffix}",
        _make_receiver(_suffix, _evt),
        methods=["POST"],
        name=f"receive_{_suffix.replace('-', '_')}",
    )


@router.get("/log")
def list_log(limit: int = 50, event_type: str | None = None) -> dict[str, Any]:
    """Inspect the receipt log — every delivery, with HMAC verify status."""
    rs = ep_sink().receipts(event_type=event_type)[-limit:]
    return {
        "count": len(rs),
        "received": [
            {
                "event": r.event_type,
                "received_at": r.received_at.isoformat(),
                "verified": r.verified,
                "event_id": r.payload.get("event_id"),
                "service_id": r.payload.get("service_id"),
            }
            for r in rs
        ],
    }


@router.post("/reset")
def reset() -> dict[str, str]:
    ep_sink().reset()
    return {"status": "reset"}
