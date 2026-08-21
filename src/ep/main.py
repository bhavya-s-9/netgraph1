"""EP-facing facade — port 8005.

Phase 5 acceptance: read-only catalog adapter. Webhook receive endpoint for
the in-cluster sim sink so tests can verify the full deliver-then-receive
loop.

Routes:
  GET  /ep/catalog/*       — adapter routes (see catalog_adapter.py)
  POST /ep/webhooks/sink   — sim EP webhook receiver
  GET  /ep/webhooks/receipts — list recent receipts
  GET  /ep/health
  GET  /health
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Header

from src.ep.catalog_adapter import router as catalog_router
from src.twin.outbound.sink import sink as ep_sink

app = FastAPI(title="Netgraph EP Adapter", version="0.1.0")
app.include_router(catalog_router)


@app.post("/ep/webhooks/sink")
async def receive_webhook(
    payload: dict[str, Any],
    x_netgraph_signature: str = Header(default=""),
) -> dict[str, Any]:
    accepted, detail = ep_sink().deliver(
        event_type=str(payload.get("event_type", "unknown")),
        payload=payload,
        signature_header=x_netgraph_signature,
    )
    return {"accepted": accepted, "detail": detail}


@app.get("/ep/webhooks/receipts")
async def list_receipts(event_type: str | None = None) -> dict[str, Any]:
    rs = ep_sink().receipts(event_type=event_type)
    return {
        "count": len(rs),
        "receipts": [
            {
                "event_type": r.event_type,
                "received_at": r.received_at.isoformat(),
                "verified": r.verified,
                "event_id": r.payload.get("event_id"),
            }
            for r in rs
        ],
    }


@app.get("/health")
@app.get("/ep/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "ep-adapter"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("src.ep.main:app", host="127.0.0.1", port=8005, reload=False)
