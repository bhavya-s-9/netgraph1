"""Internal-truth broadcast channel (operator-only).

Per ADR-0019 + `docs_netgraph/01-simulation_logic.md` "Sim and the
zero-cheat boundary". WebSocket endpoint that emits fault inject/clear
events for the operator UI's Internal Truth panel. **Never reachable by the
Agents process** — process boundary + import-guard test enforce.

Wire-up:
- `ScenarioEngine.set_emission_callback(broadcaster.on_alarm)` → engine fires
  on every primary + cascade alarm
- `ScenarioEngine.on_inject` / `on_clear` hook to broadcast the high-level
  injection event with the fault label

Per `03-transport_contracts.md`: WS auth via `?key=<INTER_SERVICE_KEY>` query
parameter, checked on accept.

Iter 6 wires the audit hook (sim POST to agents `/audit/events`). Today the
broadcaster just keeps a connected-client set + fans out JSON frames.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.websockets import WebSocketState

from src.common.config import settings
from src.common.logging import logger
from src.sim.scenarios.cascade_resolver import TargetEndpoint

router = APIRouter(prefix="/sim", tags=["sim", "internal_truth"])


@dataclass(slots=True)
class InternalTruthEvent:
    """One broadcast frame. JSON-serialisable."""

    event: str            # "fault.injected" | "fault.cleared" | "alarm.emitted"
    ts: str
    fault_id: str
    primary_device: str
    primary_interface: str | None = None
    alarm_type: str | None = None
    primacy: int | None = None
    cleared_by: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "event": self.event,
            "ts": self.ts,
            "fault_id": self.fault_id,
            "primary_device": self.primary_device,
            "primary_interface": self.primary_interface,
            "alarm_type": self.alarm_type,
            "primacy": self.primacy,
            "cleared_by": self.cleared_by,
        }


@dataclass(slots=True)
class _Subscriber:
    sock: WebSocket
    queue: asyncio.Queue[InternalTruthEvent] = field(
        default_factory=lambda: asyncio.Queue(maxsize=1000)
    )
    last_warn: float = field(default=0.0)


class InternalTruthBroadcaster:
    """Process-singleton broadcaster.

    Connection model: one async queue per subscriber. Slow consumers can't
    block fast emitters — if a queue fills, oldest events drop with a WARN.
    """

    def __init__(self) -> None:
        self._subs: list[_Subscriber] = []
        self._lock = asyncio.Lock()

    async def subscribe(self, sock: WebSocket) -> _Subscriber:
        sub = _Subscriber(sock)
        async with self._lock:
            self._subs.append(sub)
        return sub

    async def unsubscribe(self, sub: _Subscriber) -> None:
        async with self._lock:
            if sub in self._subs:
                self._subs.remove(sub)

    async def broadcast(self, event: InternalTruthEvent) -> None:
        async with self._lock:
            subs = list(self._subs)
        for sub in subs:
            try:
                sub.queue.put_nowait(event)
            except asyncio.QueueFull:
                now = time.monotonic()
                if now - sub.last_warn >= 1.0:
                    sub.last_warn = now
                    logger.bind(process="sim").warning(
                        "internal_truth queue full; dropping oldest",
                        subscriber_state=str(sub.sock.client_state),
                    )
                # Drop oldest, push new. Both ops may race with consumers.
                with contextlib.suppress(asyncio.QueueEmpty):
                    sub.queue.get_nowait()
                with contextlib.suppress(asyncio.QueueFull):
                    sub.queue.put_nowait(event)

    # --- Convenience emitters used by ScenarioEngine -----------------------

    async def emit_injected(
        self,
        *,
        fault_id: str,
        primary_device: str,
        primary_interface: str | None,
    ) -> None:
        await self.broadcast(
            InternalTruthEvent(
                event="fault.injected",
                ts=_iso_now(),
                fault_id=fault_id,
                primary_device=primary_device,
                primary_interface=primary_interface,
            )
        )

    async def emit_cleared(
        self,
        *,
        fault_id: str,
        primary_device: str,
        primary_interface: str | None,
        cleared_by: str,
    ) -> None:
        await self.broadcast(
            InternalTruthEvent(
                event="fault.cleared",
                ts=_iso_now(),
                fault_id=fault_id,
                primary_device=primary_device,
                primary_interface=primary_interface,
                cleared_by=cleared_by,
            )
        )

    async def emit_alarm(
        self,
        *,
        fault_id: str,
        alarm_type: str,
        primacy: int,
        endpoint: TargetEndpoint,
    ) -> None:
        await self.broadcast(
            InternalTruthEvent(
                event="alarm.emitted",
                ts=_iso_now(),
                fault_id=fault_id,
                primary_device=endpoint.device,
                primary_interface=endpoint.interface,
                alarm_type=alarm_type,
                primacy=primacy,
            )
        )


def _iso_now() -> str:
    return datetime.now(tz=UTC).isoformat()


_broadcaster: InternalTruthBroadcaster | None = None


def get_broadcaster() -> InternalTruthBroadcaster:
    global _broadcaster
    if _broadcaster is None:
        _broadcaster = InternalTruthBroadcaster()
    return _broadcaster


def reset_broadcaster() -> None:
    global _broadcaster
    _broadcaster = None


# --- FastAPI WebSocket route ------------------------------------------------


def _snapshot_frames() -> list[dict[str, Any]]:
    """Iter 9.4 (2026-06-01) — snapshot-on-connect: enumerate the current
    active-fault set so a UI opened mid-incident isn't blind until the
    next fault.injected event.

    Each active fault becomes one `fault.injected` frame tagged with
    `_replay: true` so subscribers can distinguish history from live.
    """
    # Late import to avoid a startup cycle with the engine.
    from src.sim.scenarios.engine import get_engine  # noqa: PLC0415

    eng = get_engine()
    out: list[dict[str, Any]] = []
    for inj in eng.active_faults():
        out.append({
            "event": "fault.injected",
            "ts": inj.injected_at.isoformat(),
            "fault_id": inj.fault_id,
            "primary_device": inj.primary_device,
            "primary_interface": inj.primary_interface,
            "alarm_type": None,
            "primacy": None,
            "cleared_by": None,
            "_replay": True,
        })
    return out


@router.websocket("/internal-truth/stream")
async def internal_truth_stream(ws: WebSocket, key: str = "") -> None:
    """Operator-only ground-truth broadcast.

    Auth: query param `?key=<INTER_SERVICE_KEY>` — checked before accept.
    Refusing in the handshake prevents the connection from existing at all,
    which is what we want for the zero-cheat boundary.

    Iter 9.4 (2026-06-01) — on accept, the broadcaster first sends a
    snapshot of currently-active faults so a UI opened mid-incident
    isn't blind. Each snapshot frame carries `_replay: true`.
    """
    if not _check_key(key):
        await ws.accept()
        await ws.close(code=4401)
        return

    # Accept BEFORE subscribing — broadcaster.subscribe() registers the
    # socket on its fan-out list, and `emit_*` can fire on the very next
    # tick. If a frame raced past `send_text` before `accept()` returned
    # the socket would be torn down with "WebSocket is not connected".
    await ws.accept()
    bcaster = get_broadcaster()
    sub = await bcaster.subscribe(ws)
    log = logger.bind(process="sim")
    log.info("internal_truth subscriber connected", client=str(ws.client))

    # Iter 9.4 — snapshot frames go out before the live drain loop.
    for frame in _snapshot_frames():
        if ws.client_state != WebSocketState.CONNECTED:
            break
        await ws.send_text(json.dumps(frame))
    log.debug("internal_truth snapshot delivered", client=str(ws.client))

    try:
        async for frame in _drain(sub):
            if ws.client_state != WebSocketState.CONNECTED:
                break
            await ws.send_text(json.dumps(frame.to_json()))
    except WebSocketDisconnect:
        log.info("internal_truth subscriber disconnected", client=str(ws.client))
    finally:
        await bcaster.unsubscribe(sub)


def _check_key(key: str) -> bool:
    from secrets import compare_digest

    return compare_digest(key, settings.inter_service_key)


async def _drain(sub: _Subscriber) -> AsyncIterator[InternalTruthEvent]:
    while True:
        evt = await sub.queue.get()
        yield evt


__all__ = [
    "InternalTruthBroadcaster",
    "InternalTruthEvent",
    "get_broadcaster",
    "internal_truth_stream",
    "reset_broadcaster",
    "router",
]
