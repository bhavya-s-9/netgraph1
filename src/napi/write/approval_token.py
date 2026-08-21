"""HITL approval tokens — single-use, role-bound, time-limited.

Round-5 acceptance (criterion 4.2):
  - Token expiry: 30–60 min standard + 10 min emergency-mode (NOT single 10 min for everything).
  - Role binding on token (Entra ID group claim → role).
    - Pre-Sales operator's token cannot approve a Mitigation push.
    - Post-Sales operator cannot approve catalog write.
    - Backbone changes require role `network_change_authority`.

The token itself is a random 128-bit hex string. We DON'T store the raw
token — only its hash. The token is presented once on issue; subsequent
calls compare hash(presented) against the stored hash.

v3 swap: the token store moves to Redis with TTL; the bcrypt of the token
moves to argon2.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

ApprovalRole = Literal[
    "presales_authority", "postsales_authority", "planning_authority",
    "network_change_authority", "incident_authority",
]

ApprovalScope = Literal[
    "presales_quote", "postsales_change", "catalog_write",
    "mitigation_push", "planning_push",
]

# Map intent_kind → which scope the token must carry.
SCOPE_BY_INTENT_KIND: dict[str, ApprovalScope] = {
    "bandwidth_upgrade": "postsales_change",
    "bandwidth_downgrade": "postsales_change",
    "path_swap": "postsales_change",
    "add_diversity": "postsales_change",
    "carrier_migration": "postsales_change",
    "rollback_bandwidth_upgrade": "postsales_change",
    "rollback_bandwidth_downgrade": "postsales_change",
    "rollback_path_swap": "postsales_change",
    "rollback_add_diversity": "postsales_change",
    "rollback_carrier_migration": "postsales_change",
    "mitigation_reroute": "mitigation_push",
    "mitigation_lsp_resignal": "mitigation_push",
}

# Role → scopes the role is authorised for.
ROLE_AUTHORISATIONS: dict[ApprovalRole, frozenset[ApprovalScope]] = {
    "presales_authority": frozenset({"presales_quote"}),
    "postsales_authority": frozenset({"postsales_change"}),
    "planning_authority": frozenset({"planning_push", "catalog_write"}),
    "incident_authority": frozenset({"mitigation_push"}),
    # Network-change-authority is the SUPER-role for backbone touches —
    # required on top of the regular per-scope authority for any P/RR change.
    "network_change_authority": frozenset({
        "postsales_change", "mitigation_push", "planning_push",
    }),
}


@dataclass(frozen=True, slots=True)
class ApprovalToken:
    token_id: str
    token_hash: str
    operator: str
    role: ApprovalRole
    scope: ApprovalScope
    issued_at: datetime
    expires_at: datetime
    consumed: bool
    emergency: bool


@dataclass(frozen=True, slots=True)
class IssuedToken:
    """Returned only at issue time — the `raw_token` is shown to the operator
    and not stored. They present it back on the push call."""
    token_id: str
    raw_token: str
    role: ApprovalRole
    scope: ApprovalScope
    expires_at: datetime


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass
class ApprovalTokenStore:
    standard_ttl_minutes: int = 30
    emergency_ttl_minutes: int = 10
    _records: dict[str, ApprovalToken] = field(default_factory=dict)

    def issue(
        self,
        *,
        operator: str,
        role: ApprovalRole,
        scope: ApprovalScope,
        emergency: bool = False,
    ) -> IssuedToken:
        """Issue a fresh token. Operator + role + scope are baked into the
        record so the push call can't repurpose the token elsewhere."""
        if scope not in ROLE_AUTHORISATIONS.get(role, frozenset()):
            raise ValueError(f"role {role!r} cannot approve scope {scope!r}")
        ttl = self.emergency_ttl_minutes if emergency else self.standard_ttl_minutes
        if not 10 <= ttl <= 60:
            raise ValueError(f"ttl {ttl} outside the 10–60 min window")
        now = datetime.now(UTC)
        raw = secrets.token_hex(16)
        token_id = f"tok-{secrets.token_hex(6)}"
        rec = ApprovalToken(
            token_id=token_id,
            token_hash=_hash(raw),
            operator=operator,
            role=role,
            scope=scope,
            issued_at=now,
            expires_at=now + timedelta(minutes=ttl),
            consumed=False,
            emergency=emergency,
        )
        self._records[token_id] = rec
        return IssuedToken(
            token_id=token_id, raw_token=raw, role=role, scope=scope,
            expires_at=rec.expires_at,
        )

    def verify(  # noqa: PLR0911
        self,
        *,
        token_id: str,
        raw_token: str,
        required_scope: ApprovalScope,
        require_network_change_role: bool = False,
        now: datetime | None = None,
        ignore_consumed: bool = False,
    ) -> ApprovalToken | None:
        """Verify a presented token. Returns the record on success, None on
        any failure (unknown token, expired, wrong scope, wrong role, already
        consumed). The caller distinguishes outcomes via the message in the
        result object — here we just return None on any failure so the
        executor can fail-closed.

        If `require_network_change_role=True` (backbone push), the token's
        role must specifically be `network_change_authority`.
        """
        now = now or datetime.now(UTC)
        rec = self._records.get(token_id)
        if rec is None:
            return None
        if rec.consumed and not ignore_consumed:
            return None
        if rec.expires_at < now:
            return None
        if rec.token_hash != _hash(raw_token):
            return None
        if required_scope not in ROLE_AUTHORISATIONS.get(rec.role, frozenset()):
            return None
        if required_scope != rec.scope:
            # Token's scope was bound at issue — must match the use.
            return None
        if require_network_change_role and rec.role != "network_change_authority":
            return None
        return rec

    def verify_and_claim(  # noqa: PLR0913
        self,
        *,
        token_id: str,
        raw_token: str,
        required_scope: ApprovalScope,
        require_network_change_role: bool = False,
        now: datetime | None = None,
    ) -> ApprovalToken | None:
        """Atomic verify + consume. Returns the record only if the token was
        valid AND not previously claimed. A second concurrent caller with
        the same token gets None — addressing the wide verify-vs-consume
        window where two executes could each pass `verify` before either
        called `consume`."""
        rec = self.verify(
            token_id=token_id, raw_token=raw_token,
            required_scope=required_scope,
            require_network_change_role=require_network_change_role,
            now=now,
        )
        if rec is None:
            return None
        # Claim — set consumed before returning, so concurrent callers' verify
        # sees consumed=True and bails. v2 is single-threaded per FastAPI
        # process; v3 puts this behind a Redis SETNX on token_id.
        self.consume(token_id)
        return rec

    def consume(self, token_id: str) -> bool:
        """Mark a token consumed after a successful push. Subsequent verifies
        return None — single-use semantics."""
        rec = self._records.get(token_id)
        if rec is None or rec.consumed:
            return False
        self._records[token_id] = ApprovalToken(
            token_id=rec.token_id,
            token_hash=rec.token_hash,
            operator=rec.operator,
            role=rec.role,
            scope=rec.scope,
            issued_at=rec.issued_at,
            expires_at=rec.expires_at,
            consumed=True,
            emergency=rec.emergency,
        )
        return True

    def get(self, token_id: str) -> ApprovalToken | None:
        return self._records.get(token_id)

    def reset(self) -> None:
        self._records.clear()


_STORE = ApprovalTokenStore()


def store() -> ApprovalTokenStore:
    return _STORE


def scope_for_intent_kind(kind: str) -> ApprovalScope | None:
    return SCOPE_BY_INTENT_KIND.get(kind)
