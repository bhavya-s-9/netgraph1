"""POST /ingest/{syslog,snmp,gnmi,telemetry}.

Per `docs_netgraph/03-transport_contracts.md` Sim → Ingest sections +
`09-api_reference.md`. Each endpoint accepts a small JSON envelope and
hands the body to the pipeline.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from src.ingest.pipeline import (
    ingest_gnmi_update,
    ingest_snmp_trap,
    ingest_syslog_line,
    ingest_telemetry_batch,
)

router = APIRouter(prefix="/ingest", tags=["ingest"])


class SyslogBatch(BaseModel):
    lines: list[str] = Field(min_length=1)
    received_at: datetime | None = None


class SnmpEnvelope(BaseModel):
    trap_oid: str
    varbinds: dict[str, Any] = Field(default_factory=dict)
    source_hostname: str
    received_at: datetime | None = None


class GnmiBatch(BaseModel):
    updates: list[dict[str, Any]] = Field(min_length=1)
    received_at: datetime | None = None


class TelemetryBatch(BaseModel):
    samples: list[dict[str, Any]] = Field(min_length=1)


@router.post("/syslog", status_code=status.HTTP_202_ACCEPTED)
async def post_syslog(batch: SyslogBatch) -> dict[str, Any]:
    accepted = 0
    skipped = 0
    for line in batch.lines:
        alarm = await ingest_syslog_line(line, received_at=batch.received_at)
        if alarm is not None:
            accepted += 1
        else:
            skipped += 1
    return {"accepted": accepted, "skipped": skipped}


@router.post("/snmp", status_code=status.HTTP_202_ACCEPTED)
async def post_snmp(envelope: SnmpEnvelope) -> dict[str, Any]:
    alarm = await ingest_snmp_trap(
        envelope.model_dump(), received_at=envelope.received_at,
    )
    return {
        "accepted": 1 if alarm is not None else 0,
        "alarm_id": alarm.alarm_id if alarm is not None else None,
    }


@router.post("/gnmi", status_code=status.HTTP_202_ACCEPTED)
async def post_gnmi(batch: GnmiBatch) -> dict[str, Any]:
    accepted = 0
    skipped = 0
    for update in batch.updates:
        alarm = await ingest_gnmi_update(update, received_at=batch.received_at)
        if alarm is not None:
            accepted += 1
        else:
            skipped += 1
    return {"accepted": accepted, "skipped": skipped}


@router.post("/telemetry", status_code=status.HTTP_202_ACCEPTED)
async def post_telemetry(batch: TelemetryBatch) -> dict[str, Any]:
    written = await ingest_telemetry_batch(batch.samples)
    return {"written": written}


__all__ = ["router"]
