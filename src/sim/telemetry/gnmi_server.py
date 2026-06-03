"""gNMI gRPC server scaffold.

Per `docs_netgraph/03-transport_contracts.md` Sim runs an OpenConfig gNMI
server on `127.0.0.1:50051`. The real gRPC wire path (proto + service
implementation) lands in Iter 3 paired with Ingest's gNMI subscriber. This
module ships the **server lifecycle scaffold** so:

- `start()` / `stop()` are awaitable (idempotent)
- The bound address + readiness is observable via `info()`
- The data plane (`gnmi_provider`) is already callable; tests verify path
  resolution today without a real gRPC channel

Behaviour:
- If pygnmi server bindings are present *and* `SIM_GNMI_GRPC_ENABLED=1`,
  attempt to start a real gRPC server (best-effort; missing protos log a
  warning and the scaffold falls back to in-process mode).
- Otherwise stay in-process: snapshot endpoints (HTTP) can read directly
  from `gnmi_provider.snapshot_*`.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
from dataclasses import dataclass, field
from typing import Any

from src.common.logging import logger
from src.sim.telemetry.gnmi_provider import snapshot_all, snapshot_device

GNMI_BIND_HOST = os.environ.get("SIM_GNMI_HOST", "127.0.0.1")
GNMI_BIND_PORT = int(os.environ.get("SIM_GNMI_PORT", "50051"))
GRPC_ENABLED = os.environ.get("SIM_GNMI_GRPC_ENABLED", "0") == "1"


@dataclass(slots=True)
class GnmiServerInfo:
    """Observable state of the scaffold."""

    bind_host: str
    bind_port: int
    grpc_enabled: bool
    running: bool = False
    mode: str = "in_process"            # "in_process" | "grpc"
    started_at_iso: str | None = None
    extras: dict[str, Any] = field(default_factory=dict)


class GnmiServer:
    """Lifecycle wrapper. Data plane lives in `gnmi_provider`."""

    def __init__(
        self,
        *,
        bind_host: str = GNMI_BIND_HOST,
        bind_port: int = GNMI_BIND_PORT,
        grpc_enabled: bool = GRPC_ENABLED,
    ) -> None:
        self._info = GnmiServerInfo(
            bind_host=bind_host,
            bind_port=bind_port,
            grpc_enabled=grpc_enabled,
        )
        self._task: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()

    @property
    def info(self) -> GnmiServerInfo:
        return self._info

    async def start(self) -> None:
        if self._info.running:
            return
        self._stop.clear()
        if self._info.grpc_enabled:
            try:
                await self._try_start_grpc()
                self._info.mode = "grpc"
            except Exception as e:  # pragma: no cover — env-dependent
                logger.bind(process="sim").warning(
                    "gnmi grpc start failed, falling back to in_process",
                    error=str(e),
                )
                self._info.mode = "in_process"
        else:
            self._info.mode = "in_process"
        self._info.running = True
        from datetime import UTC, datetime
        self._info.started_at_iso = datetime.now(tz=UTC).isoformat()

    async def stop(self) -> None:
        if not self._info.running:
            return
        self._stop.set()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._task
            self._task = None
        self._info.running = False

    async def _try_start_grpc(self) -> None:
        """Iter 3 wires the real gRPC server here. Until then, raise so
        the caller logs the fallback path."""
        raise NotImplementedError(
            "gNMI gRPC server lands in Iter 3 (Ingest pipeline pair)"
        )

    def snapshot_all(self) -> list[dict[str, Any]]:
        """JSON-safe snapshot across the fleet — used by HTTP debug route."""
        return [
            {"device": u.device, "path": u.path, "value": u.value, "ts": u.ts_iso}
            for u in snapshot_all()
        ]

    def snapshot_device(self, hostname: str) -> list[dict[str, Any]]:
        return [
            {"device": u.device, "path": u.path, "value": u.value, "ts": u.ts_iso}
            for u in snapshot_device(hostname)
        ]


_SERVER: GnmiServer | None = None


def get_gnmi_server() -> GnmiServer:
    global _SERVER
    if _SERVER is None:
        _SERVER = GnmiServer()
    return _SERVER


def reset_gnmi_server() -> None:
    global _SERVER
    _SERVER = None


__all__ = [
    "GnmiServer",
    "GnmiServerInfo",
    "get_gnmi_server",
    "reset_gnmi_server",
]
