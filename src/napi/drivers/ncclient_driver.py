"""Stub — NETCONF driver (deferred to v2)."""

from __future__ import annotations

from src.napi.drivers.base import DriverProtocol, ExecutionResult


class NcclientDriver:
    protocol: DriverProtocol = "netconf"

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
            "ncclient/NETCONF driver deferred to v2; use sim_cli driver",
        )


__all__ = ["NcclientDriver"]
