"""Phase-4 audit-round-1 regression tests — one per fixed bug, in audit order."""

from __future__ import annotations

import pytest

from src.agents.mitigation.lock_manager import manager as lock_mgr
from src.agents.postsales.change_ticket_store import store as ticket_store
from src.napi.write.approval_token import store as token_store
from src.napi.write.change_state_store import store as change_state_store
from src.napi.write.intent_schema import (
    affected_link_ids,
    context_link_ids,
    target_link_ids,
)
from src.napi.write.rollback import store as freeze_store
from src.napi.write.safety_gate import GateContext, run_safety_gates
from src.napi.write.sim_push import driver as sim_driver


@pytest.fixture(autouse=True)
def _reset() -> None:
    ticket_store().reset()
    lock_mgr().reset()
    token_store().reset()
    change_state_store().reset()
    freeze_store().reset()
    sim_driver().reset()


# ───────────────────────────── #7, #10: target/context split ─────────────────


def test_target_link_ids_excludes_migrate_from() -> None:
    intent = {
        "intent_id": "i1", "intent_kind": "path_swap", "service_id": "svc-1",
        "operations": [
            {"op": "migrate_service_path", "from": ["L-OLD"], "to": ["L-NEW"]},
        ],
    }
    targets = target_link_ids(intent)
    ctx = context_link_ids(intent)
    assert "L-NEW" in targets and "L-OLD" not in targets
    assert "L-OLD" in ctx
    # affected_link_ids stays as the union for back-compat callers.
    assert set(affected_link_ids(intent)) == {"L-OLD", "L-NEW"}


def test_maintenance_gate_ignores_from_path_under_maintenance(monkeypatch) -> None:
    """Audit #7 — moving traffic OFF an under-maintenance link is exactly
    the right move; the gate must not block it."""
    from datetime import UTC, datetime, timedelta

    from src.twin.store import maintenance as mw

    now_naive = datetime.now(UTC).replace(tzinfo=None)
    fake = mw.MaintenanceWindow(
        id="mw-old-path", source="sim", reference_id="TEST",
        starts_at=now_naive - timedelta(hours=1),
        ends_at=now_naive + timedelta(hours=1),
        affected_devices=(), affected_links=("L-OLD",),
        status="scheduled",
    )
    monkeypatch.setattr(mw, "all_windows", lambda: (fake,))

    t = ticket_store().create(
        service_id="svc-X", customer_id="cust-X", operator="alice",
        summary="swap", option_id="o", affected_link_ids=("L-NEW",),
        requires_two_person_approval=False,
    )
    ticket_store().approve(t.change_id, "bob")
    lock_mgr().try_acquire(t.change_id, frozenset({"L-NEW"}), operator="alice")
    issued = token_store().issue(
        operator="alice", role="postsales_authority", scope="postsales_change",
    )
    token_store().verify_and_claim(
        token_id=issued.token_id, raw_token=issued.raw_token,
        required_scope="postsales_change",
    )

    intent = {
        "intent_id": "i1", "intent_kind": "path_swap", "service_id": "svc-X",
        "operations": [
            {"op": "migrate_service_path", "from": ["L-OLD"], "to": ["L-NEW"]},
        ],
    }
    ctx = GateContext(
        intent=intent, change_id=t.change_id, operator="alice",
        affected_devices=("PE-1",), touches_backbone=False,
        approval_token=issued.token_id, network_team_approval_id=None,
        nso_sync_state={"PE-1": "in_sync"},
    )
    run = run_safety_gates(ctx)
    failed = {r.name for r in run.failed}
    # Old maintenance gate would have failed; with target/context split,
    # the gate now only inspects L-NEW (the target) and passes.
    assert "maintenance_window" not in failed


def test_lock_gate_requires_only_target_links() -> None:
    """Audit #10 — lock requirement covers only what we'll modify, not the
    `from` reference. A lock on L-NEW alone should pass a migrate intent."""
    t = ticket_store().create(
        service_id="svc-X", customer_id="cust-X", operator="alice",
        summary="swap", option_id="o", affected_link_ids=("L-NEW",),
        requires_two_person_approval=False,
    )
    ticket_store().approve(t.change_id, "bob")
    lock_mgr().try_acquire(t.change_id, frozenset({"L-NEW"}), operator="alice")
    issued = token_store().issue(
        operator="alice", role="postsales_authority", scope="postsales_change",
    )
    token_store().verify_and_claim(
        token_id=issued.token_id, raw_token=issued.raw_token,
        required_scope="postsales_change",
    )
    intent = {
        "intent_id": "i1", "intent_kind": "path_swap", "service_id": "svc-X",
        "operations": [
            {"op": "migrate_service_path", "from": ["L-OLD"], "to": ["L-NEW"]},
        ],
    }
    ctx = GateContext(
        intent=intent, change_id=t.change_id, operator="alice",
        affected_devices=("PE-1",), touches_backbone=False,
        approval_token=issued.token_id, network_team_approval_id=None,
        nso_sync_state={"PE-1": "in_sync"},
    )
    run = run_safety_gates(ctx)
    failed = {r.name for r in run.failed}
    assert "lock_held" not in failed


# ───────────────────────────── #8: approval_token gate is real ────────────────


def test_approval_token_gate_fails_when_token_not_claimed() -> None:
    """Audit #8 — gate must catch a token that was never claimed via the
    executor's verify_and_claim path (e.g. direct executor invocation)."""
    issued = token_store().issue(
        operator="alice", role="postsales_authority", scope="postsales_change",
    )
    # Skip verify_and_claim — simulating a caller that built GateContext
    # directly and bypassed step 2.
    t = ticket_store().create(
        service_id="svc-X", customer_id="cust-X", operator="alice",
        summary="x", option_id="o", affected_link_ids=("L-1",),
        requires_two_person_approval=False,
    )
    ticket_store().approve(t.change_id, "bob")
    lock_mgr().try_acquire(t.change_id, frozenset({"L-1"}), operator="alice")
    intent = {
        "intent_id": "i1", "intent_kind": "bandwidth_upgrade", "service_id": "svc-X",
        "operations": [
            {"op": "delta_reserve_capacity", "links": ["L-1"],
             "service_class": "real_time", "gbps_delta": 5.0},
        ],
    }
    ctx = GateContext(
        intent=intent, change_id=t.change_id, operator="alice",
        affected_devices=("PE-1",), touches_backbone=False,
        approval_token=issued.token_id, network_team_approval_id=None,
        nso_sync_state={"PE-1": "in_sync"},
    )
    run = run_safety_gates(ctx)
    failed = {r.name for r in run.failed}
    assert "approval_token" in failed


# ───────────────────────────── #9: lock_manager purge on read ────────────────


def test_lock_manager_covers_returns_false_for_expired_lock() -> None:
    """Audit #9 — covers() must purge expired locks before answering, NOT
    just on try_acquire (which is the only purge trigger the bug had)."""
    from src.agents.mitigation.lock_manager import LockManager
    mgr = LockManager(ttl_seconds=0.05)  # 50 ms — well above Windows sleep granularity
    mgr.try_acquire("CHG-X", frozenset({"L-1"}))
    assert mgr.covers("CHG-X", frozenset({"L-1"})) is True
    import time as _t
    _t.sleep(0.2)  # ample margin past 50ms expiry
    # Critical: NO try_acquire in between. Before the fix, covers() would
    # return True because _purge_expired was never invoked on read paths.
    assert mgr.covers("CHG-X", frozenset({"L-1"})) is False
    assert mgr.holder_for("CHG-X") is None


# ───────────────────────────── #14: tenant_id end-to-end ─────────────────────


def test_change_state_store_filters_by_tenant() -> None:
    """Audit #14 — list(tenant_id=X) must not return tenant Y's records."""
    cstore = change_state_store()
    cstore.create(
        push_id="psh-a", change_id="CHG-a", intent_id="i", intent_kind="bandwidth_upgrade",
        operator="alice", state="succeeded",
        gate_summary=(), intent={}, tenant_id="tenant-a",
    )
    cstore.create(
        push_id="psh-b", change_id="CHG-b", intent_id="i", intent_kind="bandwidth_upgrade",
        operator="bob", state="succeeded",
        gate_summary=(), intent={}, tenant_id="tenant-b",
    )
    a_records = cstore.list(tenant_id="tenant-a")
    assert [r.push_id for r in a_records] == ["psh-a"]
    # get() also filters.
    assert cstore.get("psh-b", tenant_id="tenant-a") is None
    assert cstore.get("psh-b", tenant_id="tenant-b") is not None
    # No filter → all records.
    assert len(cstore.list()) == 2


# ───────────────────────────── #18: sim driver skipped status ────────────────


def test_sim_push_skipped_status_for_un_attempted_bundles() -> None:
    """Audit #18 — un-attempted bundles after a mid-flight failure must
    appear in the result list with status='skipped'."""
    from src.napi.write.renderer import RenderedBundle
    drv = sim_driver()
    bundles = [
        RenderedBundle(hostname="PE-A", vendor="cisco_iosxr",
                       commands=("foo",), op_verb="reserve_capacity"),
        RenderedBundle(hostname="PE-B", vendor="cisco_iosxr",
                       commands=("bar",), op_verb="reserve_capacity"),
        RenderedBundle(hostname="PE-C", vendor="cisco_iosxr",
                       commands=("baz",), op_verb="reserve_capacity"),
    ]
    drv.inject_failure("PE-B", "fake parser error")
    results = drv.apply(bundles, push_id="psh-test")
    statuses = [r.status for r in results]
    assert statuses == ["applied", "failed", "skipped"]
    assert results[2].error == "prior bundle failed"
