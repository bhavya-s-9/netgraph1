"""Stub — real-device CLI driver (deferred to v2)."""

from __future__ import annotations

from src.napi.drivers.base import DriverProtocol, ExecutionResult


class NetmikoDriver:
    protocol: DriverProtocol = "ssh_cli"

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
            "netmiko driver deferred to v2; use sim_cli driver in this build",
        )


__all__ = ["NetmikoDriver"]
