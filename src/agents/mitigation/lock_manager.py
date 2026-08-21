"""Mitigation-interferes-with-mitigation lock manager.

Round-5: two parallel mitigations on overlapping links deadlock; the
manager rejects one with a lock-conflict explanation.

Locks are held per-link with a TTL (default 10 min — operator window for
applying the mitigation). When a new mitigation is proposed, the manager
checks for any overlap.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

DEFAULT_LOCK_TTL_SECONDS = 10 * 60


@dataclass(frozen=True, slots=True)
class LockHolder:
    mitigation_id: str
    locked_link_ids: frozenset[str]
    acquired_at_mono: float
    acquired_at_wall: datetime
    expires_at_mono: float
    operator: str | None


@dataclass(frozen=True, slots=True)
class LockOutcome:
    granted: bool
    holder: LockHolder | None
    conflict_with: LockHolder | None = None
    reason: str | None = None


@dataclass
class LockManager:
    ttl_seconds: float = DEFAULT_LOCK_TTL_SECONDS
    _holders: list[LockHolder] = field(default_factory=list)

    def _purge_expired(self) -> None:
        now = time.monotonic()
        self._holders = [h for h in self._holders if h.expires_at_mono > now]

    def try_acquire(
        self,
        mitigation_id: str,
        link_ids: frozenset[str],
        *,
        operator: str | None = None,
    ) -> LockOutcome:
        self._purge_expired()
        for h in self._holders:
            if not link_ids.isdisjoint(h.locked_link_ids):
                return LockOutcome(
                    granted=False,
                    holder=None,
                    conflict_with=h,
                    reason=(
                        f"mitigation {mitigation_id} would overlap with "
                        f"in-flight {h.mitigation_id} on links "
                        f"{sorted(link_ids & h.locked_link_ids)}"
                    ),
                )
        now_mono = time.monotonic()
        holder = LockHolder(
            mitigation_id=mitigation_id,
            locked_link_ids=link_ids,
            acquired_at_mono=now_mono,
            acquired_at_wall=datetime.now(UTC),
            expires_at_mono=now_mono + self.ttl_seconds,
            operator=operator,
        )
        self._holders.append(holder)
        return LockOutcome(granted=True, holder=holder, reason="acquired")

    def release(self, mitigation_id: str) -> bool:
        before = len(self._holders)
        self._holders = [h for h in self._holders if h.mitigation_id != mitigation_id]
        return len(self._holders) < before

    def active(self) -> list[LockHolder]:
        self._purge_expired()
        return list(self._holders)

    def prune(self) -> int:
        """Explicit caller-driven purge. Audit 4.3: `_purge_expired` only
        runs inside read paths (`holder_for`, `covers`, `try_acquire`,
        `active`). A lock held with no reads sits in `_holders` past its
        TTL until SOMETHING happens to touch the manager — a memory
        leak in long-running processes. The NAPI-Write FastAPI lifespan
        task calls `prune()` on a timer to bound the cost; v3 swap is a
        Redis TTL.

        Returns the number of holders that were dropped."""
        before = len(self._holders)
        self._purge_expired()
        return before - len(self._holders)

    def holder_for(self, mitigation_id: str) -> LockHolder | None:
        """Return the live holder keyed by mitigation_id (or change_id), or
        None if no lock is held under that id. Purges expired holders
        on every read so an expired lock never appears 'held'."""
        self._purge_expired()
        for h in self._holders:
            if h.mitigation_id == mitigation_id:
                return h
        return None

    def covers(self, mitigation_id: str, link_ids: frozenset[str]) -> bool:
        """True iff a live holder for mitigation_id covers every link in
        link_ids. Used by post-sales emit + NAPI-Write safety gate. Purges
        expired holders first so a stale lock can't satisfy the check."""
        self._purge_expired()
        h = self.holder_for(mitigation_id)
        if h is None:
            return False
        return link_ids.issubset(h.locked_link_ids)

    def reset(self) -> None:
        self._holders.clear()


_MGR = LockManager()


def manager() -> LockManager:
    return _MGR


def estimate_expiry(ttl_seconds: float = DEFAULT_LOCK_TTL_SECONDS) -> datetime:
    return datetime.now(UTC) + timedelta(seconds=ttl_seconds)
