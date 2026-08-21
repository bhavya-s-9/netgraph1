"""Driver registry — wires vendor → driver.

In v2 every vendor resolves to the NSO-mediated path (which itself delegates
to the sim driver). When v3 swap-ins land, replace per-vendor entries with
real RESTCONF/gNMI clients.
"""

from __future__ import annotations

from src.napi.read.drivers.base import (
    LATENCY_BUDGETS_MS,
    BgpTable,
    DeviceConfig,
    Driver,
    DriverError,
    DriverRegistry,
    InterfaceCounters,
    IsisState,
    LatencyBudget,
)
from src.napi.read.drivers.nso_driver import NsoDriver
from src.napi.read.drivers.sim_driver import SimDriver

_MANAGED_VENDORS = (
    "cisco_iosxe",
    "cisco_iosxr",
    "juniper_junos",
    "nokia_sros",
    "huawei_vrp",
    "ericsson",
    "palo_alto",
)


def build_default_registry() -> DriverRegistry:
    registry = DriverRegistry()
    for vendor in _MANAGED_VENDORS:
        registry.register(vendor, NsoDriver(vendor=vendor))
    registry.set_fallback(SimDriver())
    return registry


__all__ = [
    "LATENCY_BUDGETS_MS",
    "BgpTable",
    "DeviceConfig",
    "Driver",
    "DriverError",
    "DriverRegistry",
    "InterfaceCounters",
    "IsisState",
    "LatencyBudget",
    "NsoDriver",
    "SimDriver",
    "build_default_registry",
]
