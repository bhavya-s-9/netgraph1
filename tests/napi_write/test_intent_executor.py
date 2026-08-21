"""End-to-end intent executor — validate → gate → render → snapshot → push →
verify → (rollback) flow."""

from __future__ import annotations

import pytest

from src.agents.mitigation.lock_manager import manager as lock_mgr
from src.agents.postsales.change_ticket_store import store as ticket_store
from src.napi.read.drivers import build_default_registry
from src.napi.read.snapshot import SnapshotService, SnapshotStore
from src.napi.write.approval_token import store as token_store
from src.napi.write.change_state_store import store as change_state_store
from src.napi.write.intent_executor import ExecutionRequest, execute
from src.napi.write.renderer.base import RenderContext
from src.napi.write.rollback import store as freeze_store
from src.napi.write.sim_push import driver as sim_driver


@pytest.fixture(autouse=True)
def _reset() -> None:
    ticket_store().reset()
    lock_mgr().reset()
    token_store().reset()
    change_state_store().reset()
    freeze_store().reset()
    sim_driver().reset()


def _issue_token(operator: str = "alice", role="postsales_authority",
                 scope="postsales_change", emergency: bool = False):
    return token_store().issue(
        operator=operator, role=role, scope=scope, emergency=emergency,
    )


def _approved_ticket(operator: str = "alice") -> str:
    t = ticket_store().create(
        service_id="svc-X", customer_id="cust-X", operator=operator,
        summary="bw up", option_id="opt-1",
        affected_link_ids=("L-1",),
        requires_two_person_approval=False,
    )
    ticket_store().approve(t.change_id, "bob")
    return t.change_id


def _intent(link_ids: list[str], *, kind="bandwidth_upgrade") -> dict:
    return {
        "intent_id": "intent-001",
        "intent_kind": kind,
        "service_id": "svc-X",
        "operations": [
            {"op": "delta_reserve_capacity", "links": link_ids,
             "service_class": "real_time", "gbps_delta": 5.0},
        ],
        "new_path_link_ids": link_ids,
    }


def _make_request(
    *,
    change_id: str, token,
    intent: dict, services: tuple[str, ...] = ("svc-X",),
    touches_backbone: bool = False,
    nso_state: dict[str, str] | None = None,
    rollback: dict | None = None,
    overrides: dict | None = None,
) -> ExecutionRequest:
    return ExecutionRequest(
        intent=intent, rollback_intent=rollback,
        change_id=change_id, operator="alice",
        approval_token_id=token.token_id,
        approval_raw_token=token.raw_token,
        services_to_watch=services,
        touches_backbone=touches_backbone,
        network_team_approval_id=None,
        nso_sync_state=nso_state or {},
        overrides=overrides,
        verification_window_seconds=300,
        probe_interval_seconds=300,  # one sweep then exit (fast test)
        degraded_threshold_seconds=120,
        degraded_services_threshold=2,
    )


def _snapshot_service() -> SnapshotService:
    return SnapshotService(registry=build_default_registry(),
                           store=SnapshotStore())


def _stub_executor_module(monkeypatch, *, devices, vendors, regression=False):
    """Stub `render` and `run_verification` inside the executor module so
    tests don't need real topology nodes / health probes."""
    from src.napi.write import intent_executor as ie
    from src.napi.write.renderer.base import affected_devices

    ctx = RenderContext(
        devices_for_link=lambda lid: devices.get(lid, []),
        vendor_for_host=lambda h: vendors.get(h, "cisco_iosxr"),
    )

    def fake_render(intent, *, context=None):
        from src.napi.write.renderer.base import render as real_render
        return real_render(intent, context=ctx)

    def fake_affected_devices(intent, *, context=None):
        return affected_devices(intent, context=ctx)

    async def fake_verification(req):
        # Audit 4.2: real run_verification is async; stub must be too.
        from datetime import UTC, datetime

        from src.napi.write.change_state_store import VerificationResult
        now = datetime.now(UTC)
        return VerificationResult(
            started_at=now, ended_at=now,
            window_seconds=req.window_seconds, probes_run=1,
            services_observed=len(req.services_to_watch),
            services_degraded=2 if regression else 0,
            degraded_threshold_seconds=req.degraded_threshold_seconds,
            regression_detected=regression,
            regression_reason="forced for test" if regression else None,
        )

    monkeypatch.setattr(ie, "render", fake_render)
    monkeypatch.setattr(ie, "affected_devices", fake_affected_devices)
    monkeypatch.setattr(ie, "run_verification", fake_verification)


@pytest.mark.asyncio
async def test_happy_path_succeeds(monkeypatch) -> None:
    _stub_executor_module(
        monkeypatch,
        devices={"L-1": [("PAR-PE_VPN-01", "Eth0"), ("LIS-PE_VPN-01", "Eth0")]},
        vendors={"PAR-PE_VPN-01": "cisco_iosxr", "LIS-PE_VPN-01": "cisco_iosxr"},
        regression=False,
    )
    change_id = _approved_ticket()
    lock_mgr().try_acquire(change_id, frozenset({"L-1"}), operator="alice")
    token = _issue_token()
    req = _make_request(
        change_id=change_id, token=token, intent=_intent(["L-1"]),
        nso_state={"PAR-PE_VPN-01": "in_sync", "LIS-PE_VPN-01": "in_sync"},
    )
    outcome = await execute(req, snapshot_service=_snapshot_service())
    assert outcome.state == "succeeded", outcome.gate_run.failed
    assert outcome.record.verification is not None
    assert outcome.record.verification.regression_detected is False
    # Approval token consumed.
    assert token_store().consume(token.token_id) is False  # already consumed


@pytest.mark.asyncio
async def test_validation_failure_rejects_before_any_push(monkeypatch) -> None:
    _stub_executor_module(
        monkeypatch,
        devices={"L-1": [("PAR-PE_VPN-01", "Eth0")]},
        vendors={"PAR-PE_VPN-01": "cisco_iosxr"},
    )
    change_id = _approved_ticket()
    token = _issue_token()
    bad_intent = {"intent_kind": "bandwidth_upgrade"}  # missing fields
    req = _make_request(change_id=change_id, token=token, intent=bad_intent)
    outcome = await execute(req, snapshot_service=_snapshot_service())
    assert outcome.state == "rejected"
    assert sim_driver().applied_count("PAR-PE_VPN-01") == 0


@pytest.mark.asyncio
async def test_bad_token_rejects_push(monkeypatch) -> None:
    _stub_executor_module(
        monkeypatch,
        devices={"L-1": [("PAR-PE_VPN-01", "Eth0")]},
        vendors={"PAR-PE_VPN-01": "cisco_iosxr"},
    )
    change_id = _approved_ticket()
    # Issue + consume → token presented later is dead.
    token = _issue_token()
    token_store().consume(token.token_id)
    req = _make_request(
        change_id=change_id, token=token, intent=_intent(["L-1"]),
        nso_state={"PAR-PE_VPN-01": "in_sync"},
    )
    outcome = await execute(req, snapshot_service=_snapshot_service())
    assert outcome.state == "rejected"


@pytest.mark.asyncio
async def test_safety_gate_failure_blocks_push(monkeypatch) -> None:
    """No SNOW change_id → snow_change_ticket gate fails → push rejected."""
    _stub_executor_module(
        monkeypatch,
        devices={"L-1": [("PAR-PE_VPN-01", "Eth0")]},
        vendors={"PAR-PE_VPN-01": "cisco_iosxr"},
    )
    token = _issue_token()
    req = _make_request(
        change_id="CHG-DOES-NOT-EXIST", token=token,
        intent=_intent(["L-1"]),
        nso_state={"PAR-PE_VPN-01": "in_sync"},
    )
    outcome = await execute(req, snapshot_service=_snapshot_service())
    assert outcome.state == "rejected"
    failed = {r.name for r in outcome.gate_run.failed}
    assert "snow_change_ticket" in failed
    assert sim_driver().applied_count("PAR-PE_VPN-01") == 0


@pytest.mark.asyncio
async def test_regression_triggers_rollback(monkeypatch) -> None:
    _stub_executor_module(
        monkeypatch,
        devices={"L-1": [("PAR-PE_VPN-01", "Eth0")]},
        vendors={"PAR-PE_VPN-01": "cisco_iosxr"},
        regression=True,
    )
    change_id = _approved_ticket()
    lock_mgr().try_acquire(change_id, frozenset({"L-1"}), operator="alice")
    token = _issue_token()
    rollback = _intent(["L-1"], kind="rollback_bandwidth_upgrade")
    rollback["intent_id"] = "intent-rb-001"
    req = _make_request(
        change_id=change_id, token=token, intent=_intent(["L-1"]),
        nso_state={"PAR-PE_VPN-01": "in_sync"},
        rollback=rollback,
    )
    outcome = await execute(req, snapshot_service=_snapshot_service())
    assert outcome.state == "rolled_back"
    assert outcome.rollback_push_id is not None
    rec = change_state_store().get(outcome.rollback_push_id)
    assert rec is not None
    assert rec.state == "rolled_back"


@pytest.mark.asyncio
async def test_push_failure_aborts_to_freeze_point(monkeypatch) -> None:
    """Partial push (apply errored mid-stream) must NOT run the rollback
    intent — that would undo operations that were never applied. The
    correct behaviour is `rollback_failed`, with the freeze-point as the
    operator's escape hatch (audit #5)."""
    _stub_executor_module(
        monkeypatch,
        devices={"L-1": [("PAR-PE_VPN-01", "Eth0"), ("LIS-PE_VPN-01", "Eth0")]},
        vendors={"PAR-PE_VPN-01": "cisco_iosxr", "LIS-PE_VPN-01": "cisco_iosxr"},
        regression=False,
    )
    change_id = _approved_ticket()
    lock_mgr().try_acquire(change_id, frozenset({"L-1"}), operator="alice")
    token = _issue_token()
    sim_driver().inject_failure("LIS-PE_VPN-01", "fake commit-confirm timeout")
    rollback = _intent(["L-1"], kind="rollback_bandwidth_upgrade")
    rollback["intent_id"] = "intent-rb-002"
    req = _make_request(
        change_id=change_id, token=token, intent=_intent(["L-1"]),
        nso_state={"PAR-PE_VPN-01": "in_sync", "LIS-PE_VPN-01": "in_sync"},
        rollback=rollback,
    )
    outcome = await execute(req, snapshot_service=_snapshot_service())
    assert outcome.state == "rollback_failed"
    assert outcome.rollback_push_id is None  # rollback intent NOT executed
    # Freeze-point IS captured and surfaced.
    assert outcome.record.freeze_point_id is not None
    assert outcome.record.snapshot_ids
    # Per-device summary shows the host that was skipped (audit #18).
    by_host = {d.hostname: d for d in outcome.record.device_results}
    assert by_host["LIS-PE_VPN-01"].success is False
    assert by_host["LIS-PE_VPN-01"].error is not None


@pytest.mark.asyncio
async def test_freeze_point_captured_before_push(monkeypatch) -> None:
    _stub_executor_module(
        monkeypatch,
        devices={"L-1": [("PAR-PE_VPN-01", "Eth0")]},
        vendors={"PAR-PE_VPN-01": "cisco_iosxr"},
    )
    change_id = _approved_ticket()
    lock_mgr().try_acquire(change_id, frozenset({"L-1"}), operator="alice")
    token = _issue_token()
    req = _make_request(
        change_id=change_id, token=token, intent=_intent(["L-1"]),
        nso_state={"PAR-PE_VPN-01": "in_sync"},
    )
    outcome = await execute(req, snapshot_service=_snapshot_service())
    assert outcome.state == "succeeded"
    fp = freeze_store().for_push(outcome.push_id)
    assert fp is not None
    assert outcome.record.snapshot_ids
    assert outcome.record.freeze_point_id == fp.freeze_id
