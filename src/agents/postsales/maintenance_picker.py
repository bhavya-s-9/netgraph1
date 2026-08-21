"""Pick the next available maintenance window for a planned change.

Round-5 callout for Phase 4: planned ops need an "in maintenance window?"
pre-check. The post-sales agent surfaces the next slot so the operator can
schedule the SNOW change ticket against it.

v2 keys off the seed YAML loaded in `src.twin.store.maintenance`. v3 swap
is the ServiceNow Change Module's calendar.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from src.twin.store.maintenance import (
    MaintenanceWindow,
    active_windows,
    upcoming_windows,
)


def _devices_for_links(link_ids: tuple[str, ...]) -> frozenset[str]:
    """Map link_ids to the device endpoints they touch. Device-level
    maintenance windows (the dominant pattern in maintenance_seed_v2.yaml)
    don't list links, so we need to know which devices a link belongs to
    when checking conflicts."""
    if not link_ids:
        return frozenset()
    from src.solver.graph import topology
    g = topology().graph
    target = set(link_ids)
    devices: set[str] = set()
    for u, v, attrs in g.edges(data=True):
        if str(attrs.get("link_id", "")) in target:
            devices.add(u)
            devices.add(v)
    return frozenset(devices)


@dataclass(frozen=True, slots=True)
class WindowSuggestion:
    window_id: str
    starts_at: datetime
    ends_at: datetime
    affected_links: tuple[str, ...]
    affected_devices: tuple[str, ...]
    rationale: str


def _conflicts(window: MaintenanceWindow, links_to_touch: tuple[str, ...]) -> bool:
    """A window conflicts if it touches any of the links we want OR if it
    targets a device that any of those links connects to. The maintenance
    YAML uses both shapes (link-level and device-level)."""
    if not links_to_touch:
        return False
    target = set(links_to_touch)
    if target.intersection(window.affected_links):
        return True
    if window.affected_devices:
        link_devices = _devices_for_links(links_to_touch)
        if link_devices.intersection(window.affected_devices):
            return True
    return False


def next_available_window(
    *,
    links_to_touch: tuple[str, ...],
    days_ahead: int = 14,
    now: datetime | None = None,
) -> WindowSuggestion | None:
    """Returns the next maintenance window that does NOT conflict with the
    links the change will touch. Conflicts would mean both this work AND
    pre-existing carrier maintenance running on the same link.
    """
    moment = now or datetime.now().replace(tzinfo=None)
    for w in upcoming_windows(moment, days_ahead=days_ahead):
        if _conflicts(w, links_to_touch):
            continue
        return WindowSuggestion(
            window_id=w.id,
            starts_at=w.starts_at,
            ends_at=w.ends_at,
            affected_links=w.affected_links,
            affected_devices=w.affected_devices,
            rationale="next_non_conflicting_window",
        )
    return None


def in_maintenance_window_now(
    *,
    links_to_touch: tuple[str, ...],
    now: datetime | None = None,
) -> bool:
    """True if any of the touched links — OR the devices they touch — is in
    an active maintenance window. The maintenance YAML's dominant pattern
    is `affected_devices: [...]` with `affected_links: []`, so we must
    check both shapes; Phase 4 will refuse to push during either."""
    if not links_to_touch:
        return False
    moment = now or datetime.now().replace(tzinfo=None)
    target = set(links_to_touch)
    link_devices = _devices_for_links(links_to_touch)
    for w in active_windows(moment):
        if target.intersection(w.affected_links):
            return True
        if link_devices.intersection(w.affected_devices):
            return True
    return False


def suggestion_to_dict(s: WindowSuggestion | None) -> dict[str, Any]:
    if s is None:
        return {"available": False, "reason": "no_window_within_days_ahead"}
    return {
        "available": True,
        "window_id": s.window_id,
        "starts_at": s.starts_at.isoformat(),
        "ends_at": s.ends_at.isoformat(),
        "affected_links": list(s.affected_links),
        "affected_devices": list(s.affected_devices),
        "rationale": s.rationale,
    }
