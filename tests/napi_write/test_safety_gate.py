"""Safety gate — all 7 must-have pre-push gates."""

from __future__ import annotations

import pytest

from src.agents.mitigation.lock_manager import manager as lock_mgr
from src.agents.postsales.change_ticket_store import store as ticket_store
from src.napi.write.approval_token import store as token_store
from src.napi.write.safety_gate import GateContext, run_safety_gates


@pytest.fixture(autouse=True)
def _reset() -> None:
    ticket_store().reset()
    lock_mgr().reset()
    token_store().reset()


def _claim_token(operator: str = "alice") -> str:
    """Issue + claim a token so the approval_token gate has a real claimed
    record to check (audit #8: gate is no longer decorative)."""
    issued = token_store().issue(
        operator=operator, role="postsales_authority", scope="postsales_change",
    )
    token_store().verify_and_claim(
        token_id=issued.token_id, raw_token=issued.raw_token,
        required_scope="postsales_change",
    )
    return issued.token_id


def _intent(link_ids: list[str]) -> dict:
    return {
        "intent_id": "intent-001",
        "intent_kind": "bandwidth_upgrade",
        "service_id": "svc-X",
        "operations": [
            {"op": "delta_reserve_capacity", "links": link_ids,
             "service_class": "real_time", "gbps_delta": 5.0},
        ],
        "new_path_link_ids": link_ids,
    }


def _create_approved_ticket(*, requires_two_person: bool = False) -> str:
    t = ticket_store().create(
        service_id="svc-X", customer_id="cust-X", operator="alice",
        summary="bw up", option_id="opt-1",
        affected_link_ids=("L-1",),
        requires_two_person_approval=requires_two_person,
    )
    ticket_store().approve(t.change_id, "bob")
    if requires_two_person:
        ticket_store().approve(t.change_id, "carol")
    return t.change_id


def test_all_seven_gates_pass_for_a_well_formed_push() -> None:
    change_id = _create_approved_ticket()
    lock_mgr().try_acquire(change_id, frozenset({"L-1"}), operator="alice")
    ctx = GateContext(
        intent=_intent(["L-1"]),
        change_id=change_id, operator="alice",
        affected_devices=("PE-1",),
        touches_backbone=False,
        approval_token=_claim_token(),
        network_team_approval_id=None,
        nso_sync_state={"PE-1": "in_sync"},
    )
    run = run_safety_gates(ctx)
    statuses = {r.name: r.status for r in run.results}
    assert all(s in ("pass", "override") for s in statuses.values()), statuses
    assert run.push_allowed


def test_maintenance_gate_fails_when_link_in_active_window(monkeypatch) -> None:
    # Force an active window for L-MW1 covering "now".
    from datetime import UTC, datetime, timedelta

    from src.twin.store import maintenance as mw

    now_naive = datetime.now(UTC).replace(tzinfo=None)
    fake = mw.MaintenanceWindow(
        id="mw-test-99", source="sim", reference_id="TEST",
        starts_at=now_naive - timedelta(hours=1),
        ends_at=now_naive + timedelta(hours=1),
        affected_devices=(), affected_links=("L-MW1",),
        status="scheduled",
    )
    monkeypatch.setattr(mw, "all_windows", lambda: (fake,))

    change_id = _create_approved_ticket()
    lock_mgr().try_acquire(change_id, frozenset({"L-MW1"}), operator="alice")
    ctx = GateContext(
        intent=_intent(["L-MW1"]),
        change_id=change_id, operator="alice",
        affected_devices=("PE-1",),
        touches_backbone=False,
        approval_token=_claim_token(),
        network_team_approval_id=None,
        nso_sync_state={"PE-1": "in_sync"},
    )
    run = run_safety_gates(ctx)
    failed = {r.name for r in run.failed}
    assert "maintenance_window" in failed


def test_maintenance_gate_can_be_overridden_with_reason(monkeypatch) -> None:
    from datetime import UTC, datetime, timedelta

    from src.twin.store import maintenance as mw
    now_naive = datetime.now(UTC).replace(tzinfo=None)
    fake = mw.MaintenanceWindow(
        id="mw-test-100", source="sim", reference_id="TEST",
        starts_at=now_naive - timedelta(hours=1),
        ends_at=now_naive + timedelta(hours=1),
        affected_devices=(), affected_links=("L-MW2",),
        status="scheduled",
    )
    monkeypatch.setattr(mw, "all_windows", lambda: (fake,))

    change_id = _create_approved_ticket()
    lock_mgr().try_acquire(change_id, frozenset({"L-MW2"}), operator="alice")
    ctx = GateContext(
        intent=_intent(["L-MW2"]),
        change_id=change_id, operator="alice",
        affected_devices=("PE-1",),
        touches_backbone=False,
        approval_token=_claim_token(),
        network_team_approval_id=None,
        nso_sync_state={"PE-1": "in_sync"},
        overrides={"maintenance_window": "emergency-mitigation"},
    )
    run = run_safety_gates(ctx)
    overrides = {r.name for r in run.overrode}
    assert "maintenance_window" in overrides
    assert run.push_allowed


def test_snow_gate_fails_without_change_id() -> None:
    ctx = GateContext(
        intent=_intent(["L-1"]),
        change_id=None, operator="alice",
        affected_devices=("PE-1",),
        touches_backbone=False,
        approval_token=_claim_token(),
        network_team_approval_id=None,
        nso_sync_state={"PE-1": "in_sync"},
    )
    run = run_safety_gates(ctx)
    failed = {r.name for r in run.failed}
    assert "snow_change_ticket" in failed


def test_two_person_gate_fails_without_two_distinct_approvers() -> None:
    # Ticket flagged two-person but only one approver.
    t = ticket_store().create(
        service_id="svc-X", customer_id="cust-X", operator="alice",
        summary="x", option_id="o1", affected_link_ids=(),
        requires_two_person_approval=True,
    )
    ticket_store().approve(t.change_id, "bob")
    lock_mgr().try_acquire(t.change_id, frozenset({"L-1"}), operator="alice")
    ctx = GateContext(
        intent=_intent(["L-1"]),
        change_id=t.change_id, operator="alice",
        affected_devices=("PE-1",),
        touches_backbone=True,
        approval_token=_claim_token(),
        network_team_approval_id="NET-CHG-001",
        nso_sync_state={"PE-1": "in_sync"},
    )
    run = run_safety_gates(ctx)
    failed = {r.name for r in run.failed}
    assert "two_person_rule" in failed


def test_two_person_gate_enforces_backbone_even_if_ticket_flagged_single() -> None:
    """Ticket says single-person but push touches backbone → gate refuses."""
    t = ticket_store().create(
        service_id="svc-X", customer_id="cust-X", operator="alice",
        summary="x", option_id="o1", affected_link_ids=(),
        requires_two_person_approval=False,
    )
    ticket_store().approve(t.change_id, "bob")
    lock_mgr().try_acquire(t.change_id, frozenset({"L-1"}), operator="alice")
    ctx = GateContext(
        intent=_intent(["L-1"]),
        change_id=t.change_id, operator="alice",
        affected_devices=("PE-1",),
        touches_backbone=True,
        approval_token=_claim_token(),
        network_team_approval_id="NET-CHG-001",
        nso_sync_state={"PE-1": "in_sync"},
    )
    run = run_safety_gates(ctx)
    failed = {r.name for r in run.failed}
    assert "two_person_rule" in failed


def test_nso_sync_state_blocks_when_device_mid_sync() -> None:
    change_id = _create_approved_ticket()
    lock_mgr().try_acquire(change_id, frozenset({"L-1"}), operator="alice")
    ctx = GateContext(
        intent=_intent(["L-1"]),
        change_id=change_id, operator="alice",
        affected_devices=("PE-1",),
        touches_backbone=False,
        approval_token=_claim_token(),
        network_team_approval_id=None,
        nso_sync_state={"PE-1": "syncing"},
    )
    run = run_safety_gates(ctx)
    failed = {r.name for r in run.failed}
    assert "nso_sync_state" in failed


def test_network_team_gate_required_for_backbone() -> None:
    # Use two-person approved ticket since touches_backbone=True
    t = ticket_store().create(
        service_id="svc-X", customer_id="cust-X", operator="alice",
        summary="x", option_id="o1", affected_link_ids=(),
        requires_two_person_approval=True,
    )
    ticket_store().approve(t.change_id, "bob")
    ticket_store().approve(t.change_id, "carol")
    lock_mgr().try_acquire(t.change_id, frozenset({"L-1"}), operator="alice")
    ctx = GateContext(
        intent=_intent(["L-1"]),
        change_id=t.change_id, operator="alice",
        affected_devices=("PE-1",),
        touches_backbone=True,
        approval_token=_claim_token(),
        network_team_approval_id=None,  # missing
        nso_sync_state={"PE-1": "in_sync"},
    )
    run = run_safety_gates(ctx)
    failed = {r.name for r in run.failed}
    assert "network_team_approval" in failed


def test_lock_gate_fails_when_lock_does_not_cover_links() -> None:
    change_id = _create_approved_ticket()
    lock_mgr().try_acquire(change_id, frozenset({"L-OTHER"}), operator="alice")
    ctx = GateContext(
        intent=_intent(["L-1"]),  # not in the locked set
        change_id=change_id, operator="alice",
        affected_devices=("PE-1",),
        touches_backbone=False,
        approval_token=_claim_token(),
        network_team_approval_id=None,
        nso_sync_state={"PE-1": "in_sync"},
    )
    run = run_safety_gates(ctx)
    failed = {r.name for r in run.failed}
    assert "lock_held" in failed


def test_approval_token_gate_fails_without_token() -> None:
    change_id = _create_approved_ticket()
    lock_mgr().try_acquire(change_id, frozenset({"L-1"}), operator="alice")
    ctx = GateContext(
        intent=_intent(["L-1"]),
        change_id=change_id, operator="alice",
        affected_devices=("PE-1",),
        touches_backbone=False,
        approval_token=None,
        network_team_approval_id=None,
        nso_sync_state={"PE-1": "in_sync"},
    )
    run = run_safety_gates(ctx)
    failed = {r.name for r in run.failed}
    assert "approval_token" in failed
