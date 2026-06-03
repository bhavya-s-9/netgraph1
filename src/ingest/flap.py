"""Flap detection.

Per `docs_netgraph/06-algorithm_notes.md` § Flap detection + Iter 3
decision #5 (use `metadata.flapping=true` flag, not a separate state).

Rule: a `(device, interface, alarm_type)` is `FLAPPING` when its primary
alarm transitions ≥ `FLAP_TRANSITIONS` times in `FLAP_WINDOW_SEC` seconds.
Transition = down-alarm followed by up-alarm or vice-versa.
"""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Final

from src.ingest.types import NormalizedAlarm
from src.sim.scenarios.primacy import is_recovery

FLAP_WINDOW_SEC: Final[int] = 120
FLAP_TRANSITIONS: Final[int] = 5


@dataclass(slots=True)
class _Track:
    """Rolling buffer of (ts, is_down) markers."""

    events: deque[tuple[datetime, bool]] = field(
        # H30: cap at 128 so a burst can't grow the deque without bound.
        default_factory=lambda: deque(maxlen=128),
    )


class FlapDetector:
    """Per-(device, interface) transition counter."""

    def __init__(self) -> None:
        self._tracks: dict[tuple[str, str], _Track] = {}
        self._flapping: set[tuple[str, str]] = set()
        self._lock = threading.RLock()
        self._window = timedelta(seconds=FLAP_WINDOW_SEC)

    def record(self, alarm: NormalizedAlarm) -> bool:
        """Record one alarm; return True if the (device, interface) is
        now flapping."""
        key = (alarm.device, alarm.interface or "*")
        is_down = not is_recovery(alarm.alarm_type)
        with self._lock:
            track = self._tracks.setdefault(key, _Track())
            # Drop stale entries.
            cutoff = alarm.detected_at - self._window
            while track.events and track.events[0][0] < cutoff:
                track.events.popleft()
            # Only count actual transitions.
            if track.events and track.events[-1][1] == is_down:
                # Same direction — refresh timestamp without counting.
                track.events[-1] = (alarm.detected_at, is_down)
            else:
                track.events.append((alarm.detected_at, is_down))
            if self._count_transitions(track) >= FLAP_TRANSITIONS:
                self._flapping.add(key)
                return True
            self._flapping.discard(key)
            return False

    @staticmethod
    def _count_transitions(track: _Track) -> int:
        return sum(
            1 for a, b in _pairs(track.events) if a[1] != b[1]
        )

    def is_flapping(self, device: str, interface: str | None) -> bool:
        with self._lock:
            return (device, interface or "*") in self._flapping

    def reset(self) -> None:
        with self._lock:
            self._tracks.clear()
            self._flapping.clear()


def _pairs(events: deque[tuple[datetime, bool]]
           ) -> Iterator[tuple[tuple[datetime, bool], tuple[datetime, bool]]]:
    prev: tuple[datetime, bool] | None = None
    for evt in events:
        if prev is not None:
            yield prev, evt
        prev = evt


_DETECTOR: FlapDetector | None = None


def get_flap_detector() -> FlapDetector:
    global _DETECTOR
    if _DETECTOR is None:
        _DETECTOR = FlapDetector()
    return _DETECTOR


def reset_flap_detector() -> None:
    global _DETECTOR
    _DETECTOR = None


__all__ = [
    "FLAP_TRANSITIONS",
    "FLAP_WINDOW_SEC",
    "FlapDetector",
    "get_flap_detector",
    "reset_flap_detector",
]
