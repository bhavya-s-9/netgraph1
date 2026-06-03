"""Stub — gNMI driver (deferred to v2)."""

from __future__ import annotations

from src.napi.drivers.base import DriverProtocol, ExecutionResult


class GnmiDriver:
    protocol: DriverProtocol = "gnmi"

    async def execute(
        self,
        *,
        device: str,
        vendor: str,
        intent: str,
        commands: list[str],
        tenant_id: str | None = None,
    ) -> ExecutionResult:
        raise NotImplementedError(
            "gNMI driver deferred to v2; use sim_cli driver",
        )


__all__ = ["GnmiDriver"]
