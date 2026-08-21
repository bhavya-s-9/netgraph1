"""Simulated ServiceNow data seeder + reconciler.

Populates the SnowStore and ChangeTicketStore with believable demo data,
then keeps them in sync with the fault injector:

  * Every ACTIVE fiber cut → one open INC in the SnowStore
     - random field-engineer dispatch flag (60% dispatched for cuts >5 min old)
     - short_description references the device pair + link_id
  * When a cut heals → the INC transitions `in_progress` → `resolved`
     (kept in the store for the dashboard's "recently resolved" ribbon).
  * Base seed at startup: N pre-existing INCs + M pre-existing change
    tickets in various states (draft / scheduled / awaiting-approval /
    in_progress / completed). Numbers tunable via env.

Runs as a background asyncio task alongside the fault injector + tick loop.
Every 30 s reconciles state.
"""

from __future__ import annotations

import asyncio
import os
import random
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from src.agents.mitigation.snow_store import SnowIncident, store as snow_store
from src.agents.postsales.change_ticket_store import (
    ChangeTicket,
    store as change_store,
)


BASE_INCS = int(os.environ.get("NETGRAPH_SNOW_SEED_INCS", "6"))
BASE_CHANGES = int(os.environ.get("NETGRAPH_SNOW_SEED_CHANGES", "8"))
RECONCILE_SECONDS = int(os.environ.get("NETGRAPH_SNOW_RECONCILE_INTERVAL", "30"))

# Believable short descriptions — rotated per-INC on seed for variety.
_INC_TEMPLATES = (
    "Interface flapping on {device} — customer reports intermittent drops",
    "BGP session down between {device} and upstream neighbor",
    "Optical low-Rx-power alarm on {device} — likely fibre degradation",
    "High CPU on {device} — > 85% for 15 min, investigating",
    "SLA breach reported by anchor customer on link {link}",
    "MPLS tunnel down affecting real_time traffic through {device}",
)

_CHANGE_TEMPLATES = (
    ("Bandwidth upgrade 10G→20G", "bandwidth_upgrade"),
    ("Path swap to avoid Telia carrier", "carrier_migration"),
    ("Add SRLG-disjoint backup path", "add_diversity"),
    ("Migrate service to new PE_VPN device", "path_swap"),
    ("Bandwidth reduction 40G→10G (cost optimisation)", "bandwidth_downgrade"),
)

_CHANGE_STATES = ("draft", "scheduled", "in_progress", "completed")


@dataclass
class SnowSeederStats:
    seeded_incs: int = 0
    seeded_changes: int = 0
    cut_incs_opened: int = 0
    cut_incs_resolved: int = 0
    reconciles: int = 0


@dataclass
class SnowSeeder:
    stats: SnowSeederStats = field(default_factory=SnowSeederStats)
    _task: asyncio.Task[None] | None = field(init=False, default=None)
    _rng: random.Random = field(init=False)
    # Map cut link_id → inc_id so we can resolve the right one on heal.
    _cut_to_inc: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._rng = random.Random(42)

    # ─────────────── seeding ───────────────

    def seed_base_state(self, topology: Any) -> None:
        """One-shot: populate the stores with N/M records so the dashboard
        looks lived-in from t=0."""
        self._seed_base_incidents(topology)
        self._seed_base_changes(topology)

    def _seed_base_incidents(self, topology: Any) -> None:
        devices = [d.hostname for d in topology.devices][:200]
        links = [l.link_id for l in topology.links if l.link_id][:200]
        if not devices or not links:
            return
        for i in range(BASE_INCS):
            template = self._rng.choice(_INC_TEMPLATES)
            device = self._rng.choice(devices)
            link = self._rng.choice(links)
            state = self._rng.choices(
                ["new", "in_progress", "on_hold"],
                weights=[2, 5, 1], k=1,
            )[0]
            dispatched = state == "in_progress" and self._rng.random() < 0.4
            opened_min_ago = self._rng.randint(10, 600)
            inc = SnowIncident(
                inc_id=f"INC-{5000 + i:05d}",
                state=state,  # type: ignore[arg-type]
                affected_link_ids=(link,),
                affected_device_hostnames=(device,),
                field_engineer_dispatched=dispatched,
                opened_at=datetime.now(UTC) - timedelta(minutes=opened_min_ago),
                short_description=template.format(device=device, link=link),
            )
            snow_store().upsert(inc)
            self.stats.seeded_incs += 1

    def _seed_base_changes(self, topology: Any) -> None:
        # Grab a handful of real customer + service IDs so the seed looks real.
        try:
            from src.twin.store.postgres_client import client as pg_client
            pg = pg_client()
            if not pg._customers:  # noqa: SLF001
                pg.load_from_manifest()
            services = list(pg._services.values())[:200]  # noqa: SLF001
        except Exception:
            services = []
        if not services:
            return
        for i in range(BASE_CHANGES):
            svc = self._rng.choice(services)
            summary, kind = self._rng.choice(_CHANGE_TEMPLATES)
            state: str = self._rng.choices(
                _CHANGE_STATES, weights=[2, 4, 1, 3], k=1,
            )[0]
            two_person = self._rng.random() < 0.35
            n_approvers = 2 if state in ("in_progress", "completed") else self._rng.randint(0, 1)
            approvers = tuple(f"approver-{j}" for j in range(n_approvers))
            # Window: scheduled/in-progress get a real window; completed is in the past.
            now = datetime.now(UTC)
            if state == "completed":
                start = now - timedelta(days=self._rng.randint(1, 20))
                end = start + timedelta(hours=self._rng.randint(1, 6))
            elif state in ("scheduled", "in_progress"):
                offset_h = self._rng.randint(-2, 48)
                start = now + timedelta(hours=offset_h)
                end = start + timedelta(hours=self._rng.randint(1, 4))
            else:
                start = end = None
            ticket = ChangeTicket(
                change_id=f"CHG-{uuid.UUID(int=self._rng.getrandbits(128)).hex[:10].upper()}",
                service_id=svc.id,
                customer_id=svc.customer_id,
                operator=f"operator-{self._rng.randint(1, 5)}",
                state=state,  # type: ignore[arg-type]
                summary=summary,
                option_id=f"{kind}-opt-{self._rng.randint(1, 3)}",
                affected_link_ids=tuple(
                    l for l in svc.path_link_ids[:3] if l
                ) if hasattr(svc, "path_link_ids") else (),
                requires_two_person_approval=two_person,
                approvers=approvers,
                requested_window_start=start,
                requested_window_end=end,
                created_at=now - timedelta(days=self._rng.randint(0, 14)),
                tenant_id="default",
            )
            change_store()._records[ticket.change_id] = ticket  # noqa: SLF001
            self.stats.seeded_changes += 1

    # ─────────────── reconciler loop ───────────────

    async def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None

    async def _loop(self) -> None:
        while True:
            try:
                await asyncio.sleep(RECONCILE_SECONDS)
            except asyncio.CancelledError:
                raise
            try:
                self._reconcile_with_active_cuts()
                self.stats.reconciles += 1
            except asyncio.CancelledError:
                raise
            except Exception:
                import traceback
                traceback.print_exc()

    def _reconcile_with_active_cuts(self) -> None:
        """Open INCs for new cuts; resolve INCs when cuts heal."""
        try:
            from src.sim.fault_injector import store as fault_store
            active = {c.link_id: c for c in fault_store().snapshot()}
        except Exception:
            active = {}

        # Open INCs for cuts we haven't seen yet.
        for link_id, cut in active.items():
            if link_id in self._cut_to_inc:
                continue
            inc_id = f"INC-{7000 + self._rng.randint(0, 2999):05d}"
            # Field engineer dispatched if the cut has been active >5 min.
            age_s = (datetime.now(UTC) - cut.started_at.replace(tzinfo=UTC)).total_seconds()
            dispatched = age_s > 300 and self._rng.random() < 0.7
            inc = SnowIncident(
                inc_id=inc_id,
                state="in_progress",
                affected_link_ids=(link_id,),
                affected_device_hostnames=(cut.a, cut.b),
                field_engineer_dispatched=dispatched,
                opened_at=cut.started_at.replace(tzinfo=UTC),
                short_description=(
                    f"Fiber cut detected on {link_id} "
                    f"({cut.a.split('-')[0]}↔{cut.b.split('-')[0]}) — "
                    f"correlated alarm cluster on {cut.a} and {cut.b}"
                ),
            )
            snow_store().upsert(inc)
            self._cut_to_inc[link_id] = inc_id
            self.stats.cut_incs_opened += 1

        # Resolve INCs for cuts that have healed.
        healed_links = set(self._cut_to_inc) - set(active)
        for link_id in healed_links:
            inc_id = self._cut_to_inc.pop(link_id)
            existing = snow_store()._records.get(inc_id)  # noqa: SLF001
            if existing is None:
                continue
            resolved = SnowIncident(
                inc_id=existing.inc_id,
                state="resolved",
                affected_link_ids=existing.affected_link_ids,
                affected_device_hostnames=existing.affected_device_hostnames,
                field_engineer_dispatched=False,
                opened_at=existing.opened_at,
                short_description=existing.short_description + " — RESOLVED",
            )
            snow_store().upsert(resolved)
            self.stats.cut_incs_resolved += 1


_SEEDER: SnowSeeder | None = None


def seeder() -> SnowSeeder:
    global _SEEDER
    if _SEEDER is None:
        _SEEDER = SnowSeeder()
    return _SEEDER


__all__ = ["SnowSeeder", "seeder"]
