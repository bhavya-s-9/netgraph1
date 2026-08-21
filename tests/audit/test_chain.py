"""Audit chain — append, verify, retention, SIEM mirror, GDPR erasure."""

from __future__ import annotations

import pytest

from src.audit.chain import (
    HOT_WINDOW_CHANGE,
    HOT_WINDOW_READ,
    AuditChain,
    chain,
    record_agent_run,
    record_napi_write_push,
)
from src.audit.pseudo import pseudonym_map
from src.audit.siem_feed import siem_feed
from src.audit.trust_panel import (
    drift_tracker,
    fail_accumulator,
    override_tracker,
    trust_panel_payload,
)


@pytest.fixture(autouse=True)
def _reset() -> None:
    chain().reset()
    pseudonym_map().reset()
    siem_feed().reset()
    drift_tracker().reset()
    fail_accumulator().reset()
    override_tracker().reset()


def test_append_seals_with_sha256_self_hash() -> None:
    rec = chain().append(
        category="change", event="agent.run",
        operator_id="alice", tenant_id="default", payload={"k": 1},
    )
    assert rec.self_hash
    assert len(rec.self_hash) == 64  # sha-256 hex
    assert rec.prev_hash == "0" * 64
    assert rec.operator_handle.startswith("op-")


def test_chain_links_prev_to_self_hash() -> None:
    a = chain().append(
        category="change", event="agent.run", operator_id="alice",
        tenant_id="default", payload={},
    )
    b = chain().append(
        category="change", event="agent.run", operator_id="alice",
        tenant_id="default", payload={},
    )
    assert b.prev_hash == a.self_hash


def test_verify_returns_ok_on_clean_chain() -> None:
    for _ in range(5):
        chain().append(
            category="change", event="agent.run", operator_id="alice",
            tenant_id="default", payload={},
        )
    report = chain().verify()
    assert report.ok is True
    assert report.checked == 5


def test_verify_catches_tampering() -> None:
    c = chain()
    c.append(
        category="change", event="agent.run", operator_id="alice",
        tenant_id="default", payload={"v": "original"},
    )
    c.append(
        category="change", event="agent.run", operator_id="alice",
        tenant_id="default", payload={"v": "second"},
    )
    # Replace record 0 with a mutated payload (kept self_hash → broken).
    from src.audit.chain import AuditRecord
    original = c._records[0]
    tampered = AuditRecord(
        seq=original.seq, category=original.category, event=original.event,
        operator_handle=original.operator_handle, tenant_id=original.tenant_id,
        occurred_at=original.occurred_at,
        payload={"v": "tampered-by-attacker"},
        prev_hash=original.prev_hash, self_hash=original.self_hash,
    )
    c._records[0] = tampered
    report = c.verify()
    assert report.ok is False
    assert report.first_bad_seq == 0


def test_operator_handle_is_pseudonymous() -> None:
    rec = chain().append(
        category="change", event="agent.run", operator_id="alice@orange.com",
        tenant_id="default", payload={},
    )
    # The raw email never appears in the record.
    assert "alice" not in rec.operator_handle
    assert "@orange.com" not in rec.operator_handle
    # But the map can resolve back.
    assert pseudonym_map().resolve(rec.operator_handle) == "alice@orange.com"


def test_gdpr_erasure_unlinks_handle_but_chain_stays_valid() -> None:
    """Round-5 right-to-erasure: erase the mapping, the chain stays
    verifiable (handle still appears, just no longer resolves)."""
    rec = chain().append(
        category="change", event="agent.run", operator_id="alice@orange.com",
        tenant_id="default", payload={},
    )
    handle = rec.operator_handle
    pseudonym_map().erase("alice@orange.com")
    assert pseudonym_map().resolve(handle) is None
    # Chain still verifies — the audit trail is intact, just anonymised.
    assert chain().verify().ok is True


def test_pseudonym_for_same_operator_is_stable() -> None:
    h1 = pseudonym_map().pseudonym_for("alice@orange.com")
    h2 = pseudonym_map().pseudonym_for("alice@orange.com")
    assert h1 == h2


def test_siem_feed_mirrors_every_chain_append() -> None:
    record_agent_run(
        agent_name="postsales", prompt="upgrade svc-X",
        operator_id="alice", tenant_id="default",
        response_id="resp-1", trace_id=None,
        abstain=False, abstain_reason=None,
    )
    record_napi_write_push(
        push_id="psh-1", change_id="CHG-1", intent_kind="bandwidth_upgrade",
        operator_id="alice", tenant_id="default",
        state="succeeded", gate_summary=[("approval_token", "pass")],
    )
    events = siem_feed().log()
    assert len(events) == 2
    assert events[0].cim_object == "agent.run"
    assert events[1].cim_object == "napi_write.push.succeeded"
    # Pseudonymised user makes it through to SIEM.
    assert events[0].cim_user.startswith("op-")
    assert "alice" not in events[0].cim_user


def test_retention_purges_records_past_hot_window() -> None:
    """change retention = 12mo; read retention = 30d."""
    from datetime import UTC, datetime, timedelta
    c = chain()
    now = datetime.now(UTC)
    # Insert a fake "old" change (13 months ago) by hacking occurred_at.
    long_ago_change = now - HOT_WINDOW_CHANGE - timedelta(days=10)
    long_ago_read = now - HOT_WINDOW_READ - timedelta(days=10)
    c.append(
        category="change", event="agent.run", operator_id="alice",
        tenant_id="default", payload={}, occurred_at=long_ago_change,
    )
    c.append(
        category="read", event="read.topology", operator_id="alice",
        tenant_id="default", payload={}, occurred_at=long_ago_read,
    )
    c.append(
        category="change", event="agent.run", operator_id="alice",
        tenant_id="default", payload={}, occurred_at=now,
    )
    change_purged, read_purged = c.purge_older_than(now=now)
    assert change_purged == 1
    assert read_purged == 1
    # Chain still verifies after re-stamping.
    assert c.verify().ok is True


def test_per_chain_isolation() -> None:
    a = AuditChain()
    b = AuditChain()
    a.append(category="change", event="x", operator_id="op",
             tenant_id="default", payload={})
    assert len(a.list(limit=10)) == 1
    assert b.list(limit=10) == []


# ───────────────────────────── trust panel ───────────────────────────────────


def test_trust_panel_payload_has_all_widgets() -> None:
    payload = trust_panel_payload()
    assert "model_card" in payload
    assert "audit_chain" in payload
    assert "solver_vs_reality" in payload
    assert "override_count_30d" in payload
    assert "fail_accumulator" in payload


def test_drift_tracker_summary_after_samples() -> None:
    drift_tracker().record(
        push_id="psh-1", intent_kind="path_swap",
        predicted_recovery_seconds=60.0, actual_recovery_seconds=60.0,
    )
    drift_tracker().record(
        push_id="psh-2", intent_kind="path_swap",
        predicted_recovery_seconds=60.0, actual_recovery_seconds=90.0,
    )
    summary = drift_tracker().summary()
    assert summary["sample_count"] == 2
    assert 0 < summary["mean_agreement"] <= 1.0  # type: ignore[operator]


def test_fail_accumulator_groups_by_reason_and_agent() -> None:
    fa = fail_accumulator()
    fa.record(agent_name="feasibility", reason="missing_tool",
              prompt="...", trace_id=None)
    fa.record(agent_name="feasibility", reason="missing_tool",
              prompt="...", trace_id=None)
    fa.record(agent_name="postsales", reason="lock_conflict",
              prompt="...", trace_id=None)
    summary = fa.summary()
    assert summary["total"] == 3
    assert summary["by_reason"]["missing_tool"] == 2  # type: ignore[index]
    assert summary["by_agent"]["feasibility"] == 2  # type: ignore[index]


def test_override_tracker_counts_only_recent_window() -> None:
    override_tracker().record(agent_name="postsales", reason="operator override")
    assert override_tracker().count_last_days(30) == 1
