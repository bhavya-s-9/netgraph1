"""Simulated EP webhook sink — records every received delivery for tests
and the Trust Panel. v3 swap is a real customer endpoint per subscriber.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from src.twin.outbound.hmac_keys import HmacKeyRing, keyring, verify


@dataclass(frozen=True, slots=True)
class SinkReceipt:
    event_type: str
    payload: dict[str, Any]
    signature_header: str
    received_at: datetime
    verified: bool


@dataclass
class SimEpSink:
    """An in-memory sink. Verifies the HMAC against the current keyring
    so a downstream test can confirm the contract end-to-end."""
    ring: HmacKeyRing = field(default_factory=keyring)
    _receipts: list[SinkReceipt] = field(default_factory=list)
    reject_unverified: bool = True

    def deliver(
        self, event_type: str, payload: dict[str, Any], signature_header: str,
    ) -> tuple[bool, str | None]:
        import json
        body = json.dumps(payload, sort_keys=True).encode("utf-8")
        ok = verify(body, signature_header, self.ring)
        self._receipts.append(SinkReceipt(
            event_type=event_type, payload=payload,
            signature_header=signature_header,
            received_at=datetime.now(UTC),
            verified=ok,
        ))
        if not ok and self.reject_unverified:
            return False, "hmac_verification_failed"
        return True, None

    def receipts(self, *, event_type: str | None = None) -> list[SinkReceipt]:
        if event_type is None:
            return list(self._receipts)
        return [r for r in self._receipts if r.event_type == event_type]

    def reset(self) -> None:
        self._receipts.clear()


_SINK = SimEpSink()


def sink() -> SimEpSink:
    return _SINK
