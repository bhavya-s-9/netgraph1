"""Driver abstraction.

`sim_driver` is the real Iter-5 path (POSTs to `/sim/remediate`).
`netmiko_driver`, `ncclient_driver`, `gnmi_driver` are 5-line stubs
that raise `NotImplementedError` — real-device drivers deferred to v2.
"""

from __future__ import annotations

from src.napi.drivers.base import Driver, ExecutionResult, get_driver
from src.napi.drivers.sim_driver import SimDriver

__all__ = ["Driver", "ExecutionResult", "SimDriver", "get_driver"]
