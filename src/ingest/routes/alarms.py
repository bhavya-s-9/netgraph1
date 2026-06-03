"""Read endpoints over the normalized alarm log."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from src.ingest.store import get_store

router = APIRouter(tags=["ingest", "alarms"])


@router.get("/alarms")
async def list_alarms(limit: int = Query(default=100, ge=1, le=1000)) -> dict[str, Any]:
    alarms = get_store().list_alarms(limit=limit)
    return {
        "count": len(alarms),
        "items": [
            {
                "id": a.alarm_id,
                "device": a.device,
                "alarm_type": a.alarm_type,
                "severity": a.severity,
                "primacy": a.primacy,
                "interface": a.interface,
                "source_protocol": a.source_protocol,
                "detected_at": a.detected_at.isoformat(),
            }
            for a in alarms
        ],
    }


@router.get("/alarms/{alarm_id}")
async def get_alarm(alarm_id: str) -> dict[str, Any]:
    alarm = get_store().get_alarm(alarm_id)
    if alarm is None:
        raise HTTPException(404, {"error": "unknown_alarm", "alarm_id": alarm_id})
    return {
        "id": alarm.alarm_id,
        "device": alarm.device,
        "alarm_type": alarm.alarm_type,
        "severity": alarm.severity,
        "primacy": alarm.primacy,
        "interface": alarm.interface,
        "source_protocol": alarm.source_protocol,
        "probable_cause": alarm.probable_cause,
        "detected_at": alarm.detected_at.isoformat(),
        "raw_payload": alarm.raw_payload,
    }


__all__ = ["router"]
