"""Real `/twin/sync` handler.

Replaces the Iter-3 stub. Per `docs_netgraph/03-transport_contracts.md`
"Ingest → Twin: oper-status sync": Ingest POSTs state changes on
situation promotion; we update Neo4j and broadcast `twin.state_changed`.

Body shape from `03-transport_contracts.md`:

    { "device": "PE-FRA-03",
      "property": "oper_status",
      "value": "DOWN",
      "observed_at": iso8601,
      "source_alarm_id": "alarm_xyz" }

Idempotent on `(device, property, observed_at)`. `Idempotency-Key`
header honoured per `04-schema_addenda.md` § idempotency_cache.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from src.common.logging import logger
from src.twin.store import get_store
from src.twin.ws_hub import get_hub


async def apply_sync(
    *,
    device: str,
    property: str,    # noqa: A002 — match TMF wire schema
    value: Any,
    observed_at: datetime,
    source_alarm_id: str,
    tenant_id: str | None = None,
) -> dict[str, Any]:
    """Write to Neo4j + publish `twin.state_changed`."""
    store = get_store()
    try:
        updated, old_value = await store.set_device_property(
            device, property, value, tenant_id=tenant_id,
        )
    except ValueError as e:
        return {"status": "rejected", "error": str(e)}
    if not updated:
        return {"status": "unknown_device", "device": device}

    payload = {
        "device": device,
        "property": property,
        "old": old_value,
        "new": value,
        "observed_at": observed_at.isoformat(),
        "source_alarm_id": source_alarm_id,
    }
    await get_hub().publish("twin.state_changed", payload, tenant_id=tenant_id)

    logger.bind(process="twin").info(
        "twin sync applied",
        device=device, property=property, value=value,
        source_alarm_id=source_alarm_id,
    )
    return {
        "status": "applied",
        "device": device,
        "property": property,
        "value": value,
    }


__all__ = ["apply_sync"]
