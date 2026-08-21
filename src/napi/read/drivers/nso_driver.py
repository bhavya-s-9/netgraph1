"""NSO-mediated driver — managed-fleet path.

Vincent's Round-5 rule: Cisco RESTCONF-via-NSO for the managed fleet. NSO is
the view-of-truth; direct-from-device is only the fallback for unmanaged or
non-NSO inventory.

In v2 this delegates to the SimDriver for the actual response shape but tags
the result with an NSO commit-id and routes the upstream HTTP call through
the (fake) `nso_base_url`. In v3 swap `_call_nso()` with a real httpx call to
`https://{nso}/restconf/data/tailf-ncs:devices/device={hostname}/...`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from src.napi.read.drivers.base import (
    BgpTable,
    DeviceConfig,
    InterfaceCounters,
    IsisState,
)
from src.napi.read.drivers.sim_driver import SimDriver, _nso_commit_id


@dataclass
class NsoDriver:
    """v3 — RESTCONF via NSO. v2 — delegates to SimDriver."""

    vendor: str
    nso_base_url: str = "https://nso.internal.orange.fr"
    _sim: SimDriver = field(default_factory=SimDriver)

    async def get_config(self, hostname: str) -> DeviceConfig:
        # v3: GET {nso_base_url}/restconf/data/tailf-ncs:devices/device={hostname}/config
        result = await self._sim.get_config(hostname)
        return DeviceConfig(
            hostname=result.hostname,
            vendor=self.vendor,
            config_text=result.config_text,
            captured_at=result.captured_at,
            nso_commit_id=_nso_commit_id(),
            config_hash=result.config_hash,
        )

    async def get_bgp_table(self, hostname: str) -> BgpTable:
        return await self._sim.get_bgp_table(hostname)

    async def get_isis_state(self, hostname: str) -> IsisState:
        return await self._sim.get_isis_state(hostname)

    async def get_interface_counters(self, hostname: str) -> InterfaceCounters:
        return await self._sim.get_interface_counters(hostname)

    async def stream_interface_counters(
        self,
        hostname: str,
        *,
        interval_seconds: float = 5.0,
    ) -> AsyncIterator[InterfaceCounters]:
        async for snap in self._sim.stream_interface_counters(
            hostname, interval_seconds=interval_seconds
        ):
            yield snap
