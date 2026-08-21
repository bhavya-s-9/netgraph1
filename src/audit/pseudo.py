"""GDPR pseudonymisation map.

Round-5 acceptance (Phase 5, criterion 5.3):
  EP team members are EU employees. Their audit-trail actions are EU PII.
  Append-only hash chain ↔ right-to-erasure tension is resolved via
  designed pseudonymisation: the operator-id stored in the audit chain is
  a hashed handle. A separate lookup map (THIS file) maps handle → real
  operator-id and is independently erasable.

  When a GDPR erasure request lands:
    - `pseudonym_for(operator_id)` keeps returning the same handle
      (chain integrity preserved).
    - `erase(operator_id)` deletes the mapping row → handle still appears
      in the chain but no longer resolves to the real operator.

v3 swap: the in-memory dict moves to Postgres with row-level GDPR audit
of the erasure itself; pseudonym derivation uses HMAC with a Vault-stored
salt for unguessability.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime

_SALT_ENV = "NETGRAPH_AUDIT_PSEUDO_SALT"


def _derive_handle(operator_id: str, salt: str) -> str:
    """SHA-256 HMAC with the configured salt. Handle is stable for the
    same (operator_id, salt) pair, so the chain references are
    consistent across process restarts as long as the salt is."""
    return "op-" + hmac.new(
        salt.encode("utf-8"), operator_id.encode("utf-8"), hashlib.sha256,
    ).hexdigest()[:16]


@dataclass(frozen=True, slots=True)
class PseudonymEntry:
    handle: str
    operator_id: str
    first_seen_at: datetime


@dataclass
class PseudonymMap:
    salt: str = field(default_factory=lambda: os.environ.get(_SALT_ENV) or secrets.token_hex(16))
    _by_op: dict[str, PseudonymEntry] = field(default_factory=dict)
    _by_handle: dict[str, str] = field(default_factory=dict)
    _erased: set[str] = field(default_factory=set)
    # Tombstone: operator_id (sha-256 hashed, so it's not PII itself) →
    # erased-handle. Used to refuse re-derivation after GDPR erasure
    # without storing the raw erased operator id.
    _erased_op_hashes: set[str] = field(default_factory=set)

    def _hash_op(self, operator_id: str) -> str:
        return hashlib.sha256(
            (self.salt + operator_id).encode("utf-8"),
        ).hexdigest()

    def pseudonym_for(self, operator_id: str) -> str:
        if not operator_id:
            return "op-anon"
        # Audit #10: erasure is durable. If we've erased this operator_id
        # before, we MUST refuse to re-derive its handle — otherwise the
        # operator's next action silently rebinds the GDPR-erased handle
        # and the erasure is undone. Re-derived attempts return the
        # tombstone handle "op-erased-…" which never resolves.
        op_hash = self._hash_op(operator_id)
        if op_hash in self._erased_op_hashes:
            return "op-erased-" + op_hash[:12]
        existing = self._by_op.get(operator_id)
        if existing is not None:
            return existing.handle
        handle = _derive_handle(operator_id, self.salt)
        entry = PseudonymEntry(
            handle=handle, operator_id=operator_id,
            first_seen_at=datetime.now(UTC),
        )
        self._by_op[operator_id] = entry
        self._by_handle[handle] = operator_id
        return handle

    def resolve(self, handle: str) -> str | None:
        """Map handle → operator_id, unless it's been erased. The chain
        keeps the handle; this method is the only way to recover the real
        operator."""
        if handle in self._erased:
            return None
        return self._by_handle.get(handle)

    def erase(self, operator_id: str) -> tuple[bool, str | None]:
        """GDPR right-to-erasure. Returns (erased, handle_just_erased).
        The chain entries that already reference the handle stay intact
        — they just no longer resolve. The operator_id is hashed into
        `_erased_op_hashes` so re-deriving its handle is REFUSED on the
        next call (audit #10)."""
        op_hash = self._hash_op(operator_id)
        self._erased_op_hashes.add(op_hash)
        entry = self._by_op.pop(operator_id, None)
        if entry is None:
            return False, None
        self._by_handle.pop(entry.handle, None)
        self._erased.add(entry.handle)
        return True, entry.handle

    def known_handles(self) -> list[str]:
        return list(self._by_handle.keys())

    def reset(self) -> None:
        self._by_op.clear()
        self._by_handle.clear()
        self._erased.clear()
        # Must clear the operator-id-hash tombstones too — otherwise tests
        # that reset between cases can't re-create the same operator.
        self._erased_op_hashes.clear()


_MAP = PseudonymMap()


def pseudonym_map() -> PseudonymMap:
    return _MAP
