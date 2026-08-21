"""ServiceNow incident store — stand-in for SNOW REST API.

v3 swap: each method becomes an httpx call against
`/api/now/table/incident?sysparm_query=...`. The Mitigation Agent checks for
open INC + active field-engineer dispatch before proposing reroute.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

IncidentState = Literal["new", "in_progress", "on_hold", "resolved", "closed"]


@dataclass(frozen=True, slots=True)
class SnowIncident:
    inc_id: str
    state: IncidentState
    affected_link_ids: tuple[str, ...]
    affected_device_hostnames: tuple[str, ...]
    field_engineer_dispatched: bool
    opened_at: datetime
    short_description: str


@dataclass
class SnowStore:
    _records: dict[str, SnowIncident] = field(default_factory=dict)

    def upsert(self, inc: SnowIncident) -> None:
        self._records[inc.inc_id] = inc

    def open_for_link(self, link_id: str) -> list[SnowIncident]:
        return [
            i for i in self._records.values()
            if i.state in ("new", "in_progress")
            and link_id in i.affected_link_ids
        ]

    def open_for_device(self, hostname: str) -> list[SnowIncident]:
        return [
            i for i in self._records.values()
            if i.state in ("new", "in_progress")
            and hostname in i.affected_device_hostnames
        ]

    def any_field_engineer_dispatched(self, link_id: str) -> bool:
        return any(
            i.field_engineer_dispatched and link_id in i.affected_link_ids
            for i in self._records.values()
            if i.state in ("new", "in_progress")
        )

    def list_all(
        self, *, state: IncidentState | None = None,
    ) -> list[SnowIncident]:
        """Return every incident (optionally filtered by state). Used by the
        dashboard endpoint + the twin.snow_incidents_search agent tool."""
        out = list(self._records.values())
        if state is not None:
            out = [i for i in out if i.state == state]
        return out

    def list_open(self) -> list[SnowIncident]:
        """Everything not resolved/closed. Convenience for the dashboard."""
        return [
            i for i in self._records.values()
            if i.state in ("new", "in_progress", "on_hold")
        ]

    def reset(self) -> None:
        self._records.clear()


_STORE = SnowStore()


def store() -> SnowStore:
    return _STORE


def seed_test_incident(
    inc_id: str = "INC-0001",
    link_id: str = "L-test",
    field_engineer_dispatched: bool = False,
) -> SnowIncident:
    inc = SnowIncident(
        inc_id=inc_id,
        state="in_progress",
        affected_link_ids=(link_id,),
        affected_device_hostnames=(),
        field_engineer_dispatched=field_engineer_dispatched,
        opened_at=datetime.now(UTC),
        short_description=f"Test incident on {link_id}",
    )
    _STORE.upsert(inc)
    return inc
