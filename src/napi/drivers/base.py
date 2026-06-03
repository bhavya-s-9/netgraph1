"""Driver base class + protocol switcher."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

DriverProtocol = Literal["sim_cli", "ssh_cli", "netconf", "gnmi"]


@dataclass(slots=True)
class ExecutionResult:
    """Outcome of `execute` returned by every driver."""

    accepted: bool
    status_code: int
    reason: str | None = None
    raw_response: dict[str, Any] = field(default_factory=dict)


class Driver(Protocol):
    """Single-method interface every driver implements."""

    protocol: DriverProtocol

    async def execute(
        self,
        *,
        device: str,
        vendor: str,
        intent: str,
        commands: list[str],
        tenant_id: str | None = None,
    ) -> ExecutionResult: ...


def get_driver(protocol: DriverProtocol) -> Driver:
    """Pick the right driver implementation."""
    from src.napi.drivers.gnmi_driver import GnmiDriver
    from src.napi.drivers.ncclient_driver import NcclientDriver
    from src.napi.drivers.netmiko_driver import NetmikoDriver
    from src.napi.drivers.sim_driver import SimDriver

    table: dict[DriverProtocol, Driver] = {
        "sim_cli": SimDriver(),
        "ssh_cli": NetmikoDriver(),
        "netconf": NcclientDriver(),
        "gnmi": GnmiDriver(),
    }
    try:
        return table[protocol]
    except KeyError as e:
        raise ValueError(f"unknown driver protocol: {protocol!r}") from e


__all__ = ["Driver", "DriverProtocol", "ExecutionResult", "get_driver"]
