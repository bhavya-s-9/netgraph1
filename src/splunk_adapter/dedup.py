"""Tiered dedup — matches the NOC flap-suppression pattern.

Three windows, evaluated in order. First hit wins; if any tier flags the event
as duplicate, the event is dropped from publication.

  Tier 1  5 minutes   (device, code, interface)         — "same port"
  Tier 2  1 hour      (device, code)                    — "same device"
  Tier 3  until-clear (site, category, code_family)     — "site-level"

Tier 3's "until-clear" semantics: once a (site, category, code_family) opens,
further events with that key are suppressed until a clear event arrives or
the 24h hard-cap expires.

`code_family` is the first underscore-segment of the code (e.g. `BGP`, `BFD`,
`LACP`) — finer than the 13-value category so unrelated routing events at the
same site don't collapse for 24h (audit gap #9).

Clear-event detection (audit gap #3): broad heuristic — code ends with
`_UP` / `_RECOVERED` / `_RESOLVED` / `_RESTORED`, OR severity is info/notice
and the message ends with " up" / " recovered" / " resolved".

State bounds (audit gap #2): per-tier LRU caps with eviction of the oldest
entry when the bound is hit; prevents unbounded growth.

Persistence (audit gap #1): `snapshot()` returns a serialisable dict of all
state + monotonic-wall-clock anchor; `restore(snapshot, anchor)` loads it
back. Adapter saves on shutdown and restores on startup. v3 swap is Redis.
"""

from __future__ import annotations

import re
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Literal

from src.splunk_adapter.models import TwinEvent

TIER_PORT_SECONDS = 5 * 60
TIER_DEVICE_SECONDS = 60 * 60
TIER_SITE_HARD_CAP_SECONDS = 24 * 60 * 60

DEFAULT_PORT_CAP = 200_000
DEFAULT_DEVICE_CAP = 100_000
DEFAULT_SITE_CAP = 20_000

Tier = Literal["port", "device", "site"]

_CLEAR_CODE_SUFFIXES = ("_UP", "_RECOVERED", "_RESOLVED", "_RESTORED", "_CLEARED")
_CLEAR_MSG_PATTERN = re.compile(
    r"\b(up|recovered|resolved|restored|cleared)\b", re.IGNORECASE
)


@dataclass(frozen=True, slots=True)
class DedupVerdict:
    duplicate: bool
    tier: Tier | None = None
    age_seconds: float | None = None


@dataclass
class DedupStats:
    accepted: int = 0
    dropped_port: int = 0
    dropped_device: int = 0
    dropped_site: int = 0
    site_clears: int = 0
    evictions_port: int = 0
    evictions_device: int = 0
    evictions_site: int = 0


def _code_family(code: str) -> str:
    """First underscore-segment of the code — e.g. BGP_NEIGHBOR_DOWN -> BGP."""
    if not code:
        return "UNKNOWN"
    return code.split("_", 1)[0].upper()


def _is_clear(event: TwinEvent) -> bool:
    code = event.code.upper()
    if any(code.endswith(s) for s in _CLEAR_CODE_SUFFIXES):
        return True
    if event.severity in ("info", "notice", "debug"):
        # Look at the tail of the message — "Interface GE0/0/1 changed state to up"
        tail = event.message.strip().lower().split()[-3:]
        if not tail:
            return False
        if _CLEAR_MSG_PATTERN.search(" ".join(tail)):
            return True
    return False


@dataclass
class TieredDedup:
    """In-memory, monotonic-time-based tiered dedup with bounded LRU eviction."""

    port_cap: int = DEFAULT_PORT_CAP
    device_cap: int = DEFAULT_DEVICE_CAP
    site_cap: int = DEFAULT_SITE_CAP
    _port_seen: OrderedDict[tuple[str, str, str, str], float] = field(default_factory=OrderedDict)
    _device_seen: OrderedDict[tuple[str, str, str], float] = field(default_factory=OrderedDict)
    _site_open: OrderedDict[tuple[str, str, str, str], float] = field(default_factory=OrderedDict)
    stats: DedupStats = field(default_factory=DedupStats)

    def _now(self) -> float:
        return time.monotonic()

    def _port_key(self, e: TwinEvent, tenant_id: str) -> tuple[str, str, str, str]:
        return (tenant_id, e.device, e.code, e.interface or "")

    def _device_key(self, e: TwinEvent, tenant_id: str) -> tuple[str, str, str]:
        return (tenant_id, e.device, e.code)

    def _site_key(self, e: TwinEvent, tenant_id: str) -> tuple[str, str, str, str] | None:
        if e.site is None:
            return None
        return (tenant_id, e.site, e.category, _code_family(e.code))

    def _bump(self, store: OrderedDict[Any, float], key: Any, now: float) -> None:
        store[key] = now
        store.move_to_end(key, last=True)

    def _evict_if_over(
        self,
        store: OrderedDict[Any, float],
        cap: int,
        counter_attr: str,
    ) -> None:
        while len(store) > cap:
            store.popitem(last=False)
            setattr(self.stats, counter_attr, getattr(self.stats, counter_attr) + 1)

    def submit(self, event: TwinEvent, *, tenant_id: str = "default") -> DedupVerdict:
        """Decide whether to publish. Updates internal state regardless."""
        now = self._now()

        if _is_clear(event):
            site_key = self._site_key(event, tenant_id)
            if site_key and site_key in self._site_open:
                del self._site_open[site_key]
                self.stats.site_clears += 1
            self._port_seen.pop(self._port_key(event, tenant_id), None)
            self._device_seen.pop(self._device_key(event, tenant_id), None)
            self.stats.accepted += 1
            return DedupVerdict(duplicate=False)

        # Tier 1: port-level.
        port_key = self._port_key(event, tenant_id)
        prev = self._port_seen.get(port_key)
        if prev is not None and (now - prev) < TIER_PORT_SECONDS:
            self.stats.dropped_port += 1
            self._port_seen.move_to_end(port_key, last=True)
            return DedupVerdict(duplicate=True, tier="port", age_seconds=now - prev)
        self._bump(self._port_seen, port_key, now)
        self._evict_if_over(self._port_seen, self.port_cap, "evictions_port")

        # Tier 2: device-level.
        device_key = self._device_key(event, tenant_id)
        prev = self._device_seen.get(device_key)
        if prev is not None and (now - prev) < TIER_DEVICE_SECONDS:
            self.stats.dropped_device += 1
            self._device_seen.move_to_end(device_key, last=True)
            return DedupVerdict(duplicate=True, tier="device", age_seconds=now - prev)
        self._bump(self._device_seen, device_key, now)
        self._evict_if_over(self._device_seen, self.device_cap, "evictions_device")

        # Tier 3: site-category-code_family until-clear.
        site_key = self._site_key(event, tenant_id)
        if site_key is not None:
            opened = self._site_open.get(site_key)
            if opened is not None:
                age = now - opened
                if age < TIER_SITE_HARD_CAP_SECONDS:
                    self.stats.dropped_site += 1
                    self._site_open.move_to_end(site_key, last=True)
                    return DedupVerdict(duplicate=True, tier="site", age_seconds=age)
            self._bump(self._site_open, site_key, now)
            self._evict_if_over(self._site_open, self.site_cap, "evictions_site")

        self.stats.accepted += 1
        return DedupVerdict(duplicate=False)

    def snapshot(self) -> dict[str, Any]:
        """Serialisable state snapshot for persistence. Stores key-age pairs
        (durations — clock-domain-independent) plus the wall-clock save
        timestamp so restore can add elapsed-since-save. Monotonic-clock
        values are NOT in the payload — they're meaningless across
        process restarts."""
        now_mono = self._now()
        return {
            "version": 1,
            "saved_at_wall": time.time(),
            "port": [
                [list(k), now_mono - ts] for k, ts in self._port_seen.items()
            ],
            "device": [
                [list(k), now_mono - ts] for k, ts in self._device_seen.items()
            ],
            "site": [
                [list(k), now_mono - ts] for k, ts in self._site_open.items()
            ],
            "stats": self.stats.__dict__,
        }

    def restore(self, snap: dict[str, Any]) -> None:
        """Restore from a `snapshot()`. Drops entries that have aged past
        their tier window since the snapshot was taken.

        Audit 1.2: `elapsed_since_save = max(0.0, ...)` floors a backward
        wall-clock jump so stale keys never look YOUNGER than they were
        at save. An UPPER bound is also enforced: if the snapshot is
        older than the longest tier window (`TIER_SITE_HARD_CAP_SECONDS`,
        from a months-ago shutdown or a forward clock jump), every entry
        would be expired anyway — discard the whole snapshot rather than
        loading dead state and pretending it's live."""
        if not isinstance(snap, dict) or snap.get("version") != 1:
            return
        saved_wall = float(snap.get("saved_at_wall", time.time()))
        elapsed_since_save = max(0.0, time.time() - saved_wall)
        if elapsed_since_save >= TIER_SITE_HARD_CAP_SECONDS:
            # Snapshot is older than every tier window — nothing to keep.
            return
        now_mono = self._now()
        self._port_seen.clear()
        self._device_seen.clear()
        self._site_open.clear()

        for raw_k, age_at_save in snap.get("port", []):
            effective_age = age_at_save + elapsed_since_save
            if effective_age >= TIER_PORT_SECONDS:
                continue
            self._port_seen[tuple(raw_k)] = now_mono - effective_age
        for raw_k, age_at_save in snap.get("device", []):
            effective_age = age_at_save + elapsed_since_save
            if effective_age >= TIER_DEVICE_SECONDS:
                continue
            self._device_seen[tuple(raw_k)] = now_mono - effective_age
        for raw_k, age_at_save in snap.get("site", []):
            effective_age = age_at_save + elapsed_since_save
            if effective_age >= TIER_SITE_HARD_CAP_SECONDS:
                continue
            self._site_open[tuple(raw_k)] = now_mono - effective_age

        stats_dict = snap.get("stats") or {}
        if isinstance(stats_dict, dict):
            for k, v in stats_dict.items():
                if hasattr(self.stats, k):
                    setattr(self.stats, k, v)

    def reset(self) -> None:
        self._port_seen.clear()
        self._device_seen.clear()
        self._site_open.clear()
        self.stats = DedupStats()
