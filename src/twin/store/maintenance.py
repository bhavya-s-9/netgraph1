"""Maintenance window store — loads seed YAML in v2.

v3 swap: replace YAML loader with ServiceNow Change Module poller +
LLM-parsed carrier mailbox events. Same shape.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml

_YAML = Path(__file__).resolve().parents[3] / "data" / "maintenance_seed_v2.yaml"

MaintenanceStatus = Literal["scheduled", "active", "completed", "cancelled"]
MaintenanceSource = Literal["sim", "servicenow", "carrier_email", "vendor_portal"]


@dataclass(frozen=True, slots=True)
class MaintenanceWindow:
    id: str
    source: MaintenanceSource
    reference_id: str
    starts_at: datetime
    ends_at: datetime
    affected_devices: tuple[str, ...]
    affected_links: tuple[str, ...]
    status: MaintenanceStatus
    notes: str | None = None

    def covers(self, when: datetime) -> bool:
        return self.starts_at <= when <= self.ends_at

    def affects_device(self, hostname: str) -> bool:
        return hostname in self.affected_devices

    def affects_link(self, link_id: str) -> bool:
        return link_id in self.affected_links


def _parse_dt(value: object) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.replace(tzinfo=None)
        return value
    s = str(value)
    return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=None)


@lru_cache(maxsize=1)
def all_windows() -> tuple[MaintenanceWindow, ...]:
    raw = yaml.safe_load(_YAML.read_text(encoding="utf-8"))
    out: list[MaintenanceWindow] = []
    for r in raw["windows"]:
        out.append(
            MaintenanceWindow(
                id=r["id"],
                source=r["source"],
                reference_id=r["reference_id"],
                starts_at=_parse_dt(r["starts_at"]),
                ends_at=_parse_dt(r["ends_at"]),
                affected_devices=tuple(r.get("affected_devices") or ()),
                affected_links=tuple(r.get("affected_links") or ()),
                status=r["status"],
                notes=r.get("notes"),
            )
        )
    return tuple(out)


def active_windows(now: datetime) -> tuple[MaintenanceWindow, ...]:
    return tuple(w for w in all_windows() if w.covers(now) and w.status != "cancelled")


def upcoming_windows(now: datetime, days_ahead: int = 7) -> tuple[MaintenanceWindow, ...]:
    end_horizon = datetime.fromtimestamp(now.timestamp() + days_ahead * 86400)
    return tuple(
        w for w in all_windows()
        if now <= w.starts_at <= end_horizon and w.status == "scheduled"
    )


def device_under_maintenance(hostname: str, now: datetime) -> MaintenanceWindow | None:
    for w in active_windows(now):
        if w.affects_device(hostname):
            return w
    return None


def link_under_maintenance(link_id: str, now: datetime) -> MaintenanceWindow | None:
    """Return the active window if a link is under maintenance now."""
    for w in active_windows(now):
        if w.affects_link(link_id):
            return w
    return None


def windows_affecting_device(hostname: str) -> tuple[MaintenanceWindow, ...]:
    """All windows (past + future + active) that mention the device."""
    return tuple(w for w in all_windows() if w.affects_device(hostname))


def windows_affecting_link(link_id: str) -> tuple[MaintenanceWindow, ...]:
    return tuple(w for w in all_windows() if w.affects_link(link_id))


_NOTIFIED_WINDOWS: set[str] = set()


def fire_maintenance_starting_notifications(
    now: datetime, *, lead_minutes: int = 60,
) -> int:
    """Audit #2 — emit `service.maintenance_starting` for every window
    that begins within `lead_minutes` and hasn't been notified yet.

    v2 invocation: called from the What-If dashboard composer once per
    render so the demo can see receipts fire on a fresh start. v3 will
    invoke from a cron-like background task and pull last-notified
    timestamps from Postgres so process restarts don't re-fire.
    """
    from src.twin.outbound.ep_webhooks import emit_maintenance_starting
    horizon = datetime.fromtimestamp(now.timestamp() + lead_minutes * 60)
    fired = 0
    for w in all_windows():
        if w.status != "scheduled":
            continue
        if not (now <= w.starts_at <= horizon):
            continue
        if w.id in _NOTIFIED_WINDOWS:
            continue
        emit_maintenance_starting(
            window_id=w.id,
            starts_at=w.starts_at.isoformat(),
            affected_devices=list(w.affected_devices),
            affected_services=[],  # v3 joins against BSS
            notification_lead_minutes=lead_minutes,
        )
        _NOTIFIED_WINDOWS.add(w.id)
        fired += 1
    return fired


def reset_notifications() -> None:
    """Test hook — clear the de-dup memo so re-running fires again."""
    _NOTIFIED_WINDOWS.clear()


__all__ = [
    "MaintenanceSource",
    "MaintenanceStatus",
    "MaintenanceWindow",
    "active_windows",
    "all_windows",
    "device_under_maintenance",
    "link_under_maintenance",
    "upcoming_windows",
    "windows_affecting_device",
    "windows_affecting_link",
]
