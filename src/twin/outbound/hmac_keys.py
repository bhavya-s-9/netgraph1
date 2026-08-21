"""HMAC signing keys with rotation + dual-key window.

Round-5 acceptance (Phase 5, criterion 5.1):
  - Single key forever is a security smell.
  - Rotation cadence (default 30 days).
  - Dual-key window during rotation so receivers can verify against either
    the old or the new key while operators rotate their pinned config.

Model:
  active_key   — used to SIGN every new webhook.
  pending_key  — newly-rotated key. ALSO accepted on the verify side for
                 a `dual_key_seconds` overlap. After that overlap the
                 pending key becomes the active key, and the old active
                 key is retired.

Each key has a `key_id` the receiver picks for header lookup
(`X-Netgraph-Signature: kid=k-...; sig=hex-digest`). v3 swap: this becomes
HashiCorp Vault rotation; the contract (key_id + active + pending) stays.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

DEFAULT_ROTATION_DAYS = 30
DEFAULT_DUAL_KEY_SECONDS = 24 * 3600  # one full day overlap


@dataclass(frozen=True, slots=True)
class HmacKey:
    key_id: str
    secret_hex: str
    created_at: datetime


@dataclass
class HmacKeyRing:
    rotation_period: timedelta = field(
        default_factory=lambda: timedelta(days=DEFAULT_ROTATION_DAYS),
    )
    dual_key_window: timedelta = field(
        default_factory=lambda: timedelta(seconds=DEFAULT_DUAL_KEY_SECONDS),
    )
    _active: HmacKey | None = None
    _pending: HmacKey | None = None
    _pending_promoted_at: datetime | None = None
    _retired: list[HmacKey] = field(default_factory=list)

    def _now(self) -> datetime:
        return datetime.now(UTC)

    def _new_key(self) -> HmacKey:
        return HmacKey(
            key_id=f"k-{secrets.token_hex(4)}",
            secret_hex=secrets.token_hex(32),
            created_at=self._now(),
        )

    def bootstrap(self) -> HmacKey:
        """Idempotent: create an active key if none exists yet."""
        if self._active is None:
            self._active = self._new_key()
        return self._active

    def rotate(self) -> tuple[HmacKey, HmacKey]:
        """Generate a new active key. Both keys verify for `dual_key_window`;
        signing switches immediately. A second `rotate()` inside that window
        used to orphan the original key (overwrote _pending without retiring
        the prior _pending). Now we explicitly retire the prior pending
        before promoting the current active to pending — every key the
        ring ever held is reachable from `retired_keys` for audit."""
        self._retire_expired_pending()
        self.bootstrap()
        prev_active = self._active
        assert prev_active is not None  # set by bootstrap()
        # If a prior pending is still in the dual-key window, retire it now
        # rather than silently overwriting (audit #12).
        if self._pending is not None:
            self._retired.append(self._pending)
            self._pending = None
            self._pending_promoted_at = None
        new_key = self._new_key()
        self._pending = prev_active
        self._pending_promoted_at = self._now()
        self._active = new_key
        return new_key, prev_active

    def retired_keys(self) -> list[HmacKey]:
        """All keys that have left the ring — kept for audit so an operator
        can trace any signature header back to a known key id."""
        self._retire_expired_pending()
        return list(self._retired)

    def _retire_expired_pending(self) -> None:
        if self._pending is None or self._pending_promoted_at is None:
            return
        if self._now() - self._pending_promoted_at >= self.dual_key_window:
            self._retired.append(self._pending)
            self._pending = None
            self._pending_promoted_at = None

    def signing_key(self) -> HmacKey:
        self.bootstrap()
        assert self._active is not None
        return self._active

    def verify_keys(self) -> list[HmacKey]:
        """All keys that should accept verification right now."""
        self._retire_expired_pending()
        self.bootstrap()
        out: list[HmacKey] = []
        if self._active:
            out.append(self._active)
        if self._pending:
            out.append(self._pending)
        return out

    def reset(self) -> None:
        self._active = None
        self._pending = None
        self._pending_promoted_at = None
        self._retired.clear()


_RING = HmacKeyRing()


def keyring() -> HmacKeyRing:
    return _RING


def sign(payload: bytes, key: HmacKey) -> str:
    """SHA-256 HMAC of the payload, hex-encoded."""
    return hmac.new(
        key.secret_hex.encode("ascii"), payload, hashlib.sha256,
    ).hexdigest()


def verify(payload: bytes, signature_header: str, ring: HmacKeyRing) -> bool:
    """Header format: `kid=<key_id>; sig=<hex>`. Returns True iff a verify
    key matching that kid signs to the same digest. Tolerant of extra
    whitespace; case-insensitive on hex."""
    parts = {
        p.split("=", 1)[0].strip(): p.split("=", 1)[1].strip()
        for p in signature_header.split(";") if "=" in p
    }
    kid = parts.get("kid")
    sig = parts.get("sig", "").lower()
    if not kid or not sig:
        return False
    for k in ring.verify_keys():
        if k.key_id != kid:
            continue
        expected = sign(payload, k).lower()
        if hmac.compare_digest(expected, sig):
            return True
    return False
