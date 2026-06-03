"""Fan out scenario-engine alarms to syslog + SNMP emitters.

Per `docs_netgraph/01-simulation_logic.md` "Telemetry on inject". Every
alarm the scenario engine fires (primary + cascade + recovery) flows
through this dispatcher to the per-protocol emitters. gNMI uses change-
triggered snapshots from the registry, so it's not pushed per-alarm here.
"""

from __future__ import annotations

from typing import Any

from src.common.logging import logger
from src.sim.scenarios.cascade_resolver import TargetEndpoint
from src.sim.telemetry.snmp_emitter import get_snmp_emitter
from src.sim.telemetry.syslog_emitter import get_syslog_emitter


async def dispatch_alarm(
    *,
    fault_id: str,
    alarm_type: str,
    primacy: int,    # noqa: ARG001 — kept for engine callback signature
    endpoint: TargetEndpoint,
) -> dict[str, Any]:
    """Render + emit on every transport. Returns a small dict for logging."""
    syslog = get_syslog_emitter()
    snmp = get_snmp_emitter()
    syslog_record = await syslog.emit_alarm(
        device_hostname=endpoint.device,
        alarm_type=alarm_type,
        fault_id=fault_id,
        target_interface=endpoint.interface,
    )
    trap_record = await snmp.emit_alarm(
        device_hostname=endpoint.device,
        alarm_type=alarm_type,
        fault_id=fault_id,
        target_interface=endpoint.interface,
    )
    result = {
        "syslog_emitted": syslog_record is not None,
        "snmp_emitted": trap_record is not None,
        "device": endpoint.device,
        "alarm_type": alarm_type,
        "fault_id": fault_id,
    }
    logger.bind(process="sim").debug("alarm dispatched", **result)
    return result


def wire_engine() -> None:
    """Install dispatch_alarm on the scenario engine's emission slot."""
    from src.sim.scenarios.engine import get_engine

    get_engine().set_emission_callback(dispatch_alarm)


__all__ = ["dispatch_alarm", "wire_engine"]
