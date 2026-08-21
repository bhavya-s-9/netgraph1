"""Append-only audit chain — SHA-256-linked records.

Round-5 acceptance (Phase 5, criterion 5.3):
  - Outbound SIEM feed (Splunk Enterprise Security style — handled in
    siem_feed.py, this file just produces the records).
  - GDPR right-to-erasure resolved via pseudonymisation (pseudo.py).
  - Retention: 12 months hot / 7 years archive for change records;
    30 days hot / 12 months archive for read records.
    `purge_older_than(...)` enforces hot-window cutoff.

Record categories (drive retention):
  - `change` — solver invocations that mutated state, agent decisions,
    HITL approvals, NAPI-Write pushes, rollbacks, PDF generations,
    workspace state changes. 12mo hot.
  - `read`   — bare lookups / queries. 30d hot.

Each record's `prev_hash` is the SHA-256 digest of the previous record's
serialised form. `head_hash` is what /audit/verify checks against. A
single mutation in a past record changes every subsequent hash → the
verifier catches tampering.

v3 swap: in-memory tail moves to Postgres `audit_chain` table; archive
records flush to S3 with key=hash(prefix+monthly_bucket).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from src.audit.pseudo import pseudonym_map

RecordCategory = Literal["change", "read"]

# Retention windows from Round-5.
HOT_WINDOW_CHANGE = timedelta(days=365)
HOT_WINDOW_READ = timedelta(days=30)


@dataclass(frozen=True, slots=True)
class AuditRecord:
    seq: int
    category: RecordCategory
    event: str                  # e.g. "agent.run", "napi_write.push.succeeded"
    operator_handle: str        # pseudonymised — NEVER store the raw id here
    tenant_id: str
    occurred_at: datetime
    payload: dict[str, Any]
    prev_hash: str
    self_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "category": self.category,
            "event": self.event,
            "operator_handle": self.operator_handle,
            "tenant_id": self.tenant_id,
            "occurred_at": self.occurred_at.isoformat(),
            "payload": self.payload,
            "prev_hash": self.prev_hash,
            "self_hash": self.self_hash,
        }


def _digest_for(rec: AuditRecord) -> str:
    """SHA-256 over the canonical record fields EXCEPT self_hash."""
    body = {
        "seq": rec.seq,
        "category": rec.category,
        "event": rec.event,
        "operator_handle": rec.operator_handle,
        "tenant_id": rec.tenant_id,
        "occurred_at": rec.occurred_at.isoformat(),
        "payload": rec.payload,
        "prev_hash": rec.prev_hash,
    }
    return hashlib.sha256(
        json.dumps(body, sort_keys=True, default=str).encode("utf-8"),
    ).hexdigest()


@dataclass(frozen=True, slots=True)
class VerifyReport:
    ok: bool
    checked: int
    head_hash: str
    first_bad_seq: int | None = None
    reason: str | None = None


@dataclass
class AuditChain:
    _records: list[AuditRecord] = field(default_factory=list)
    _genesis_prev: str = "0" * 64

    def append(  # noqa: PLR0913
        self,
        *,
        category: RecordCategory,
        event: str,
        operator_id: str,
        tenant_id: str,
        payload: dict[str, Any] | None = None,
        occurred_at: datetime | None = None,
    ) -> AuditRecord:
        """Pseudonymises the operator before chaining. Returns the appended
        record."""
        handle = pseudonym_map().pseudonym_for(operator_id)
        prev_hash = self._records[-1].self_hash if self._records else self._genesis_prev
        seq = (self._records[-1].seq + 1) if self._records else 0
        rec = AuditRecord(
            seq=seq,
            category=category,
            event=event,
            operator_handle=handle,
            tenant_id=tenant_id,
            occurred_at=occurred_at or datetime.now(UTC),
            payload=payload or {},
            prev_hash=prev_hash,
            self_hash="",
        )
        # Two-stage: compute hash on the body, then re-construct with hash
        # filled in (frozen dataclass).
        digest = _digest_for(rec)
        sealed = AuditRecord(
            seq=rec.seq,
            category=rec.category,
            event=rec.event,
            operator_handle=rec.operator_handle,
            tenant_id=rec.tenant_id,
            occurred_at=rec.occurred_at,
            payload=rec.payload,
            prev_hash=rec.prev_hash,
            self_hash=digest,
        )
        self._records.append(sealed)
        # Mirror to SIEM feed — every chain append is corp-security-visible.
        # Local import avoids circular siem_feed → chain → siem_feed.
        from src.audit.siem_feed import siem_feed
        siem_feed().emit(sealed)
        return sealed

    def verify(self) -> VerifyReport:
        """Walk the chain end-to-end. Returns ok=False on the first broken
        link with the seq of the bad record."""
        prev_hash = self._genesis_prev
        for rec in self._records:
            if rec.prev_hash != prev_hash:
                return VerifyReport(
                    ok=False, checked=rec.seq,
                    head_hash=prev_hash,
                    first_bad_seq=rec.seq,
                    reason=(
                        f"prev_hash mismatch at seq {rec.seq}: expected "
                        f"{prev_hash[:8]}…, got {rec.prev_hash[:8]}…"
                    ),
                )
            if _digest_for(rec) != rec.self_hash:
                return VerifyReport(
                    ok=False, checked=rec.seq,
                    head_hash=prev_hash,
                    first_bad_seq=rec.seq,
                    reason=f"self_hash mismatch at seq {rec.seq}",
                )
            prev_hash = rec.self_hash
        return VerifyReport(
            ok=True, checked=len(self._records),
            head_hash=prev_hash,
        )

    def list(
        self,
        *,
        category: RecordCategory | None = None,
        event_prefix: str | None = None,
        tenant_id: str | None = None,
        limit: int = 100,
    ) -> list[AuditRecord]:
        out = list(self._records)
        if category is not None:
            out = [r for r in out if r.category == category]
        if event_prefix is not None:
            out = [r for r in out if r.event.startswith(event_prefix)]
        if tenant_id is not None:
            out = [r for r in out if r.tenant_id == tenant_id]
        return out[-limit:]

    def get(self, seq: int) -> AuditRecord | None:
        if seq < 0 or seq >= len(self._records):
            return None
        return self._records[seq]

    def head_hash(self) -> str:
        return self._records[-1].self_hash if self._records else self._genesis_prev

    def purge_older_than(
        self, *, now: datetime | None = None,
    ) -> tuple[int, int]:
        """Apply retention policy — remove records past their HOT window.
        Returns (change_purged, read_purged). v3 hands records to the
        archive store before deletion; v2 just drops them so the in-memory
        tail stays bounded.

        Purging changes the chain head hash. Audit #11: before re-stamping
        we append a synthetic `audit.retention_purge` entry recording the
        pre-purge head_hash + the counts, so:
          - SIEM consumers see the purge as a discrete event and can
            re-align their cached head hash without a silent break.
          - The post-restamp chain still contains the proof that a purge
            happened (the new entry is itself in the kept set).

        v3 will mark purged records as "archived in S3 at key=..." rather
        than rewriting hashes; the in-process v2 model rewrites because
        nothing else references hashes yet.
        """
        now = now or datetime.now(UTC)
        change_cutoff = now - HOT_WINDOW_CHANGE
        read_cutoff = now - HOT_WINDOW_READ
        kept: list[AuditRecord] = []
        change_purged = 0
        read_purged = 0
        for r in self._records:
            cutoff = change_cutoff if r.category == "change" else read_cutoff
            if r.occurred_at < cutoff:
                if r.category == "change":
                    change_purged += 1
                else:
                    read_purged += 1
                continue
            kept.append(r)
        if change_purged == 0 and read_purged == 0:
            return 0, 0
        # Record the purge as a chain entry FIRST (before re-stamp), so the
        # event itself ends up in the kept set with the pre-purge head hash
        # in its payload. Bypasses `append()` to avoid the SIEM bridge here
        # — we want to construct the record manually and include it in
        # restamping. The SIEM emit happens at the very end on the sealed
        # record.
        pre_purge_head = kept[-1].self_hash if kept else self._genesis_prev
        purge_marker = AuditRecord(
            seq=(kept[-1].seq + 1) if kept else 0,
            category="change", event="audit.retention_purge",
            operator_handle="op-system",
            tenant_id="default",
            occurred_at=now,
            payload={
                "change_purged": change_purged,
                "read_purged": read_purged,
                "pre_purge_head_hash": pre_purge_head,
            },
            prev_hash="",
            self_hash="",
        )
        kept.append(purge_marker)
        # Re-stamp: walk kept, fix prev_hash + self_hash starting from
        # genesis.
        prev_hash = self._genesis_prev
        restamped: list[AuditRecord] = []
        for r in kept:
            rebuilt = AuditRecord(
                seq=r.seq, category=r.category, event=r.event,
                operator_handle=r.operator_handle, tenant_id=r.tenant_id,
                occurred_at=r.occurred_at, payload=r.payload,
                prev_hash=prev_hash, self_hash="",
            )
            digest = _digest_for(rebuilt)
            sealed = AuditRecord(
                seq=rebuilt.seq, category=rebuilt.category, event=rebuilt.event,
                operator_handle=rebuilt.operator_handle,
                tenant_id=rebuilt.tenant_id,
                occurred_at=rebuilt.occurred_at, payload=rebuilt.payload,
                prev_hash=rebuilt.prev_hash, self_hash=digest,
            )
            restamped.append(sealed)
            prev_hash = digest
        self._records = restamped
        # Emit the purge marker to SIEM so corp security sees the audit
        # boundary explicitly.
        from src.audit.siem_feed import siem_feed
        siem_feed().emit(restamped[-1])
        return change_purged, read_purged

    def reset(self) -> None:
        self._records.clear()


_CHAIN = AuditChain()


def chain() -> AuditChain:
    return _CHAIN


# ───────────────────────────── convenience emitters ───────────────────────────


def record_agent_run(
    *, agent_name: str, prompt: str, operator_id: str, tenant_id: str,
    response_id: str, trace_id: str | None, abstain: bool,
    abstain_reason: str | None,
) -> AuditRecord:
    return chain().append(
        category="change",
        event="agent.run",
        operator_id=operator_id,
        tenant_id=tenant_id,
        payload={
            "agent_name": agent_name,
            "prompt_excerpt": prompt[:240],
            "response_id": response_id,
            "trace_id": trace_id,
            "abstain": abstain,
            "abstain_reason": abstain_reason,
        },
    )


def record_napi_write_push(
    *, push_id: str, change_id: str, intent_kind: str, operator_id: str,
    tenant_id: str, state: str, gate_summary: list[tuple[str, str]],
    rollback_push_id: str | None = None,
) -> AuditRecord:
    return chain().append(
        category="change",
        event=f"napi_write.push.{state}",
        operator_id=operator_id, tenant_id=tenant_id,
        payload={
            "push_id": push_id, "change_id": change_id,
            "intent_kind": intent_kind, "state": state,
            "gates": gate_summary,
            "rollback_push_id": rollback_push_id,
        },
    )


def record_hitl_approval(
    *, change_id: str, approver_id: str, tenant_id: str, role: str,
    decision: str,
) -> AuditRecord:
    return chain().append(
        category="change",
        event="hitl.approval",
        operator_id=approver_id, tenant_id=tenant_id,
        payload={
            "change_id": change_id, "role": role, "decision": decision,
        },
    )


def record_solver_run(
    *, function: str, operator_id: str, tenant_id: str,
    inputs_summary: dict[str, Any], proof_hash: str,
) -> AuditRecord:
    return chain().append(
        category="change",
        event=f"solver.{function}",
        operator_id=operator_id, tenant_id=tenant_id,
        payload={
            "function": function,
            "inputs_summary": inputs_summary,
            "proof_hash": proof_hash,
        },
    )


def record_read(
    *, surface: str, operator_id: str, tenant_id: str,
    detail: dict[str, Any] | None = None,
) -> AuditRecord:
    return chain().append(
        category="read",
        event=f"read.{surface}",
        operator_id=operator_id, tenant_id=tenant_id,
        payload=detail or {},
    )
