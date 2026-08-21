"""Post-Sales Agent — service lookup, options, intent/rollback, ticket, agent flow."""

from __future__ import annotations

import pytest

from src.agents._base.llm import FinalResponse, StubLLM, ToolCall
from src.agents.mitigation.lock_manager import manager as lock_mgr
from src.agents.postsales.agent import build_agent
from src.agents.postsales.change_options import (
    ChangeRequest,
    detail_option,
    enumerate_options,
)
from src.agents.postsales.change_ticket_store import store as ticket_store
from src.agents.postsales.intent_builder import build_intent, build_rollback
from src.agents.postsales.maintenance_picker import (
    in_maintenance_window_now,
    next_available_window,
)
from src.agents.postsales.service_lookup import get_service


@pytest.fixture(autouse=True)
def _reset_state() -> None:
    ticket_store().reset()
    lock_mgr().reset()


@pytest.fixture
def real_service_id() -> str:
    # svc-000000 always exists in the BSS manifest.
    s = get_service("svc-000000")
    if s is None:
        pytest.skip("BSS manifest not bootstrapped")
    return s.id


# ─────────────────────────────── service_lookup ────────────────────────────────


def test_service_lookup_returns_record(real_service_id: str) -> None:
    s = get_service(real_service_id)
    assert s is not None
    assert s.id == real_service_id
    assert s.customer_id
    assert s.bandwidth_gbps > 0
    assert s.endpoint_a_pop and s.endpoint_b_pop
    # link_ids derived from device sequence — non-empty for healthy services.
    assert len(s.path_link_ids) >= 1


def test_service_lookup_missing_returns_none() -> None:
    assert get_service("svc-doesnotexist") is None


# ─────────────────────────────── change_options ────────────────────────────────


def test_enumerate_bandwidth_upgrade_returns_options(real_service_id: str) -> None:
    s = get_service(real_service_id)
    assert s is not None
    req = ChangeRequest(
        service_id=real_service_id,
        kind="bandwidth_upgrade",
        target_bandwidth_gbps=s.bandwidth_gbps * 2,
    )
    result = enumerate_options(req)
    assert result.options
    assert result.current_bandwidth_gbps == s.bandwidth_gbps
    # At least one option should target the new bandwidth.
    targets = {o.new_bandwidth_gbps for o in result.options}
    assert s.bandwidth_gbps * 2 in targets


def test_enumerate_downgrade_only_if_target_is_lower(real_service_id: str) -> None:
    s = get_service(real_service_id)
    assert s is not None
    # Asking for downgrade with same or higher target → no options.
    req = ChangeRequest(
        service_id=real_service_id,
        kind="bandwidth_downgrade",
        target_bandwidth_gbps=s.bandwidth_gbps,
    )
    assert enumerate_options(req).options == ()
    # Lower target → at least one option.
    req2 = ChangeRequest(
        service_id=real_service_id,
        kind="bandwidth_downgrade",
        target_bandwidth_gbps=max(0.1, s.bandwidth_gbps * 0.5),
    )
    assert enumerate_options(req2).options


def test_enumerate_path_swap_returns_alternatives(real_service_id: str) -> None:
    req = ChangeRequest(service_id=real_service_id, kind="path_swap")
    result = enumerate_options(req)
    # Path swap should find ≥1 alternative for most service corridors.
    # Some corridors may have only one feasible path; tolerate empty.
    for opt in result.options:
        assert opt.kind == "path_swap"
        assert opt.new_path_link_ids


def test_enumerate_add_diversity(real_service_id: str) -> None:
    req = ChangeRequest(service_id=real_service_id, kind="add_diversity")
    result = enumerate_options(req)
    assert result.options
    opt = result.options[0]
    # Either it's truly disjoint, or we surface why not.
    if opt.feasible:
        assert opt.backup_path_link_ids
    else:
        assert opt.binding_constraints


def test_enumerate_carrier_migration_with_forbidden(real_service_id: str) -> None:
    req = ChangeRequest(
        service_id=real_service_id,
        kind="carrier_migration",
        forbidden_carriers=frozenset({"telia"}),
    )
    result = enumerate_options(req)
    # If options come back, none should use Telia.
    for opt in result.options:
        if opt.feasible:
            assert "telia" not in opt.carriers_after


def test_carrier_migration_with_no_forbidden_returns_explainer(real_service_id: str) -> None:
    """No forbidden_carriers should surface an infeasible 'missing arg'
    explainer rather than a silent empty list."""
    req = ChangeRequest(
        service_id=real_service_id,
        kind="carrier_migration",
        forbidden_carriers=frozenset(),
    )
    result = enumerate_options(req)
    assert len(result.options) == 1
    opt = result.options[0]
    assert opt.feasible is False
    assert "forbidden_carriers_required" in opt.binding_constraints


def test_enumerate_unknown_service_returns_empty() -> None:
    req = ChangeRequest(service_id="nope", kind="bandwidth_upgrade")
    result = enumerate_options(req)
    assert result.options == ()
    assert result.current_bandwidth_gbps == 0


def test_detail_option_roundtrip(real_service_id: str) -> None:
    """Deterministic ids — re-enumerating the same request reproduces the
    same option_ids, so Turn 2 (detail) and Turn 3 (execute) can address
    the option Turn 1 emitted."""
    s = get_service(real_service_id)
    assert s is not None
    req = ChangeRequest(
        service_id=real_service_id, kind="bandwidth_upgrade",
        target_bandwidth_gbps=s.bandwidth_gbps * 2,
    )
    result = enumerate_options(req)
    if not result.options:
        pytest.skip("no options for this service")
    first_id = result.options[0].option_id
    found, full = detail_option(req, first_id)
    assert found is not None
    assert found.option_id == first_id
    assert full.options[0].option_id == first_id
    not_found, _ = detail_option(req, "opt-doesnotexist")
    assert not_found is None


def test_option_ids_are_stable_across_calls(real_service_id: str) -> None:
    s = get_service(real_service_id)
    assert s is not None
    req = ChangeRequest(
        service_id=real_service_id, kind="bandwidth_upgrade",
        target_bandwidth_gbps=s.bandwidth_gbps * 2,
    )
    a = enumerate_options(req)
    b = enumerate_options(req)
    assert [o.option_id for o in a.options] == [o.option_id for o in b.options]


# ─────────────────────────────── intent + rollback ────────────────────────────


def test_intent_and_rollback_for_bandwidth_upgrade(real_service_id: str) -> None:
    s = get_service(real_service_id)
    assert s is not None
    req = ChangeRequest(
        service_id=real_service_id, kind="bandwidth_upgrade",
        target_bandwidth_gbps=s.bandwidth_gbps * 2,
    )
    result = enumerate_options(req)
    if not result.options:
        pytest.skip("no upgrade options")
    opt = result.options[0]
    intent = build_intent(s, opt)
    rollback = build_rollback(s, opt)
    assert intent["intent_kind"] == "bandwidth_upgrade"
    assert intent["service_id"] == s.id
    assert intent["target_bandwidth_gbps"] == s.bandwidth_gbps * 2
    assert intent["operations"]
    assert rollback["intent_kind"] == "rollback_bandwidth_upgrade"
    assert rollback["restore_bandwidth_gbps"] == s.bandwidth_gbps


def test_intent_for_add_diversity_has_backup_path(real_service_id: str) -> None:
    s = get_service(real_service_id)
    assert s is not None
    req = ChangeRequest(service_id=real_service_id, kind="add_diversity")
    result = enumerate_options(req)
    if not result.options or not result.options[0].feasible:
        pytest.skip("no diversity option")
    opt = result.options[0]
    intent = build_intent(s, opt)
    install_op = next(
        (o for o in intent["operations"] if o["op"] == "install_backup_path"), None
    )
    assert install_op is not None
    assert install_op["backup_links"]


# ─────────────────────────────── change_ticket_store ──────────────────────────


def test_change_ticket_create_needs_one_distinct_approver() -> None:
    """Operator is never auto-credited — a single-person ticket still needs
    one approver who is distinct from the operator."""
    store = ticket_store()
    ticket = store.create(
        service_id="svc-X",
        customer_id="cust-X",
        operator="alice",
        summary="upgrade BW",
        option_id="opt-1",
        affected_link_ids=("L-1", "L-2"),
        requires_two_person_approval=False,
    )
    assert ticket.change_id.startswith("CHG-")
    assert store.fully_approved(ticket.change_id) is False
    store.approve(ticket.change_id, "bob")
    assert store.fully_approved(ticket.change_id) is True


def test_change_ticket_two_person_requires_two_distinct_approvers() -> None:
    """Two-person rule: two approvers, neither equal to the operator."""
    store = ticket_store()
    ticket = store.create(
        service_id="svc-X",
        customer_id="cust-X",
        operator="alice",
        summary="backbone reroute",
        option_id="opt-2",
        affected_link_ids=("L-bb-1",),
        requires_two_person_approval=True,
    )
    assert store.fully_approved(ticket.change_id) is False
    store.approve(ticket.change_id, "bob")
    assert store.fully_approved(ticket.change_id) is False  # one isn't enough
    store.approve(ticket.change_id, "carol")
    assert store.fully_approved(ticket.change_id) is True


def test_change_ticket_operator_self_approval_never_credits() -> None:
    """If the operator tries to approve their own ticket, that approval
    must not count toward the two-person quorum."""
    store = ticket_store()
    ticket = store.create(
        service_id="svc-X", customer_id="cust-X", operator="alice",
        summary="x", option_id="o", affected_link_ids=(),
        requires_two_person_approval=True,
    )
    store.approve(ticket.change_id, "alice")  # operator self-approving
    assert store.fully_approved(ticket.change_id) is False
    store.approve(ticket.change_id, "bob")
    assert store.fully_approved(ticket.change_id) is False  # still one valid
    store.approve(ticket.change_id, "carol")
    assert store.fully_approved(ticket.change_id) is True


# ─────────────────────────────── maintenance_picker ───────────────────────────


def test_next_available_window_returns_a_slot() -> None:
    # Pass links that won't conflict with any active seeded window.
    suggestion = next_available_window(
        links_to_touch=("L-postsales-test-only",), days_ahead=30,
    )
    # Could be None if no maintenance seed exists; just verify shape.
    if suggestion is not None:
        assert suggestion.window_id
        assert suggestion.ends_at > suggestion.starts_at


def test_in_maintenance_window_now_for_unknown_link_is_false() -> None:
    assert in_maintenance_window_now(links_to_touch=("L-not-in-any-window",)) is False


# ─────────────────────────────── agent multi-turn ─────────────────────────────


def test_agent_turn1_enumerate_options(real_service_id: str) -> None:
    """Turn 1: operator asks 'what are the ways to upgrade svc-X to 20G?'."""
    s = get_service(real_service_id)
    assert s is not None
    target = s.bandwidth_gbps * 2
    llm = StubLLM(script=[
        ToolCall(
            name="service.lookup",
            arguments={"service_id": real_service_id},
            tool_call_id="t1",
        ),
        ToolCall(
            name="changes.enumerate",
            arguments={
                "service_id": real_service_id,
                "kind": "bandwidth_upgrade",
                "target_bandwidth_gbps": target,
            },
            tool_call_id="t2",
        ),
        FinalResponse(
            markdown=(
                f"Three ways to take {real_service_id} from "
                f"{s.bandwidth_gbps:g} to {target:g} Gbps. "
                "See numbered list."
            ),
        ),
    ])
    agent = build_agent(llm)
    resp = agent.run(f"What are the ways to upgrade {real_service_id} to {target:g}G?")
    assert resp.abstain is False
    tools_called = [r.tool for r in resp.tool_call_log]
    assert tools_called == ["service.lookup", "changes.enumerate"]
    enumerate_result = resp.tool_call_log[1].result
    assert enumerate_result["n_options"] >= 1


def test_agent_can_clarify_without_service_lookup() -> None:
    """service.lookup is NOT statically mandatory (changed from earlier
    design). The agent must be able to ask a clarifying question when
    the user hasn't named a specific service — without that, the chat
    UX hard-abstains on every generic prompt. The HARD safety gates
    (lock_manager + emit_intent_and_ticket) are still enforced
    dynamically via `arms_mandatory`."""
    llm = StubLLM(script=[
        FinalResponse(markdown="Which service did you have in mind?"),
    ])
    agent = build_agent(llm)
    resp = agent.run("I want to upgrade something")
    assert resp.abstain is False
    assert "service" in resp.markdown.lower()


def test_agent_execute_emits_intent_and_creates_ticket(real_service_id: str) -> None:
    """Turn 3: 'execute option opt-X' — agent acquires lock with a change_id,
    passes the SAME change_id to emit, intent + ticket are produced."""
    s = get_service(real_service_id)
    assert s is not None
    target = s.bandwidth_gbps * 2
    enum_req = ChangeRequest(
        service_id=real_service_id, kind="bandwidth_upgrade",
        target_bandwidth_gbps=target,
    )
    pre = enumerate_options(enum_req)
    if not pre.options:
        pytest.skip("no upgrade options for sample service")
    chosen = pre.options[0]
    touched_links = list(chosen.new_path_link_ids or s.path_link_ids) + list(
        chosen.backup_path_link_ids
    )

    llm = StubLLM(script=[
        ToolCall(
            name="service.lookup",
            arguments={"service_id": real_service_id},
            tool_call_id="t1",
        ),
        ToolCall(
            name="lock_manager.try_acquire",
            arguments={
                "change_id": "chg-pending-001",
                "link_ids": touched_links,
            },
            tool_call_id="t2",
        ),
        ToolCall(
            name="changes.emit_intent_and_ticket",
            arguments={
                "service_id": real_service_id,
                "kind": "bandwidth_upgrade",
                "option_id": chosen.option_id,
                "change_id": "chg-pending-001",
                "target_bandwidth_gbps": target,
                "operator": "alice",
            },
            tool_call_id="t3",
        ),
        FinalResponse(
            markdown=(
                f"Executed. Intent emitted for {real_service_id} at {target:g} Gbps."
            ),
        ),
    ])
    agent = build_agent(llm)
    resp = agent.run(f"Execute option {chosen.option_id}")
    assert resp.abstain is False
    emit_result = next(
        r for r in resp.tool_call_log if r.tool == "changes.emit_intent_and_ticket"
    ).result
    assert "error" not in emit_result, emit_result
    assert emit_result["change_id"].startswith("CHG-")
    assert emit_result["intent"]["target_bandwidth_gbps"] == target
    assert emit_result["rollback_intent"]["restore_bandwidth_gbps"] == s.bandwidth_gbps


def test_emit_refuses_when_lock_not_held(real_service_id: str) -> None:
    """If the operator skips lock_manager.try_acquire, emit must refuse."""
    s = get_service(real_service_id)
    assert s is not None
    target = s.bandwidth_gbps * 2
    enum_req = ChangeRequest(
        service_id=real_service_id, kind="bandwidth_upgrade",
        target_bandwidth_gbps=target,
    )
    pre = enumerate_options(enum_req)
    if not pre.options:
        pytest.skip("no upgrade options for sample service")
    chosen = pre.options[0]

    llm = StubLLM(script=[
        ToolCall(
            name="service.lookup",
            arguments={"service_id": real_service_id},
            tool_call_id="t1",
        ),
        ToolCall(
            name="changes.emit_intent_and_ticket",
            arguments={
                "service_id": real_service_id,
                "kind": "bandwidth_upgrade",
                "option_id": chosen.option_id,
                "change_id": "chg-not-acquired",
                "target_bandwidth_gbps": target,
                "operator": "alice",
            },
            tool_call_id="t2",
        ),
        FinalResponse(markdown="Refused — lock not held.", abstain=True,
                      abstain_reason="lock_not_held"),
    ])
    agent = build_agent(llm)
    resp = agent.run(f"Execute option {chosen.option_id}")
    emit_result = next(
        r for r in resp.tool_call_log if r.tool == "changes.emit_intent_and_ticket"
    ).result
    assert emit_result["error"] == "lock_not_held"


def test_agent_lock_conflict_blocks_execution(real_service_id: str) -> None:
    """If another change holds the lock on the affected links, the agent
    should see granted=False and abstain rather than push."""
    # Pre-acquire the lock for some other change.
    lock_mgr().try_acquire("CHG-existing", frozenset({"L-conflict"}))

    llm = StubLLM(script=[
        ToolCall(
            name="service.lookup",
            arguments={"service_id": real_service_id},
            tool_call_id="t1",
        ),
        ToolCall(
            name="lock_manager.try_acquire",
            arguments={
                "change_id": "CHG-new",
                "link_ids": ["L-conflict"],
            },
            tool_call_id="t2",
        ),
        FinalResponse(
            markdown="Lock conflict with CHG-existing — abstaining.",
            abstain=True,
            abstain_reason="lock_conflict",
        ),
    ])
    agent = build_agent(llm)
    resp = agent.run("execute change")
    assert resp.abstain is True
    lock_result = next(
        r for r in resp.tool_call_log if r.tool == "lock_manager.try_acquire"
    ).result
    assert lock_result["granted"] is False
    assert lock_result["conflict_with"] == "CHG-existing"


def test_blast_radius_excludes_self(real_service_id: str) -> None:
    """Blast radius must count OTHER services, not the service being changed."""
    from src.agents.postsales.change_options import _blast_radius_estimate
    s = get_service(real_service_id)
    assert s is not None
    if not s.path_link_ids:
        pytest.skip("service has no derived link_ids")
    excluded = _blast_radius_estimate(s.path_link_ids, exclude_service_id=s.id)
    included = _blast_radius_estimate(s.path_link_ids, exclude_service_id=None)
    assert included == excluded + 1


def test_add_diversity_does_not_require_two_person(real_service_id: str) -> None:
    """Adding a backup leaves the primary untouched — no two-person gate."""
    req = ChangeRequest(service_id=real_service_id, kind="add_diversity")
    result = enumerate_options(req)
    if not result.options:
        pytest.skip("no diversity options")
    for opt in result.options:
        assert opt.requires_two_person_approval is False


def test_inplace_upgrade_uses_delta_op(real_service_id: str) -> None:
    """In-place bandwidth upgrade should emit a single delta op so the
    capacity book is never charged old+new on the same links at once."""
    s = get_service(real_service_id)
    assert s is not None
    req = ChangeRequest(
        service_id=real_service_id, kind="bandwidth_upgrade",
        target_bandwidth_gbps=s.bandwidth_gbps * 2,
    )
    result = enumerate_options(req)
    inplace = next(
        (o for o in result.options
         if o.feasible and o.new_path_link_ids == s.path_link_ids),
        None,
    )
    if inplace is None:
        pytest.skip("no in-place option for this service")
    intent = build_intent(s, inplace)
    ops = intent["operations"]
    assert len(ops) == 1
    assert ops[0]["op"] == "delta_reserve_capacity"
    assert ops[0]["gbps_delta"] == s.bandwidth_gbps  # 2x - 1x = +1x
    rb = build_rollback(s, inplace)
    rb_ops = rb["operations"]
    assert len(rb_ops) == 1
    assert rb_ops[0]["op"] == "delta_reserve_capacity"
    assert rb_ops[0]["gbps_delta"] == -s.bandwidth_gbps


def test_emit_passes_tenant_id_to_ticket(real_service_id: str) -> None:
    """tenant_id from the service record flows through to the change ticket."""
    s = get_service(real_service_id)
    assert s is not None
    target = s.bandwidth_gbps * 2
    pre = enumerate_options(ChangeRequest(
        service_id=real_service_id, kind="bandwidth_upgrade",
        target_bandwidth_gbps=target,
    ))
    if not pre.options:
        pytest.skip("no upgrade options")
    chosen = pre.options[0]
    touched = list(chosen.new_path_link_ids or s.path_link_ids) + list(
        chosen.backup_path_link_ids
    )
    llm = StubLLM(script=[
        ToolCall(name="service.lookup",
                 arguments={"service_id": real_service_id},
                 tool_call_id="t1"),
        ToolCall(name="lock_manager.try_acquire",
                 arguments={"change_id": "chg-tenant-test", "link_ids": touched},
                 tool_call_id="t2"),
        ToolCall(name="changes.emit_intent_and_ticket",
                 arguments={
                     "service_id": real_service_id,
                     "kind": "bandwidth_upgrade",
                     "option_id": chosen.option_id,
                     "change_id": "chg-tenant-test",
                     "target_bandwidth_gbps": target,
                     "operator": "alice",
                 },
                 tool_call_id="t3"),
        FinalResponse(markdown="done."),
    ])
    resp = build_agent(llm).run("execute")
    emit = next(r for r in resp.tool_call_log
                if r.tool == "changes.emit_intent_and_ticket").result
    assert "error" not in emit, emit
    assert emit["tenant_id"] == s.tenant_id
    assert emit["change_ticket"]["tenant_id"] == s.tenant_id
    # Ticket lookup by tenant filters correctly.
    stored = ticket_store().list(tenant_id=s.tenant_id)
    assert any(t.change_id == emit["change_id"] for t in stored)


def test_maintenance_window_picker_respects_device_level_windows() -> None:
    """The dominant YAML pattern is `affected_devices: [...]` with empty
    `affected_links`. The picker must skip slots that touch the same device
    even when no explicit link_ids are listed."""
    from src.solver.graph import topology
    g = topology().graph
    # Find any link that touches PAR-P-01 — seed mw-001 covers that device.
    target_device = "PAR-P-01"
    target_link: str | None = None
    for u, v, attrs in g.edges(data=True):
        if target_device in (u, v):
            target_link = str(attrs.get("link_id"))
            if target_link:
                break
    if target_link is None:
        pytest.skip("no link touching PAR-P-01 in the topology")
    # Use a moment AFTER the mw-001 window starts so it shows as conflicting
    # when we look at the next non-conflicting slot. The picker should skip
    # mw-001 entirely (it's device-level) — we verify by asking for a window
    # in a horizon that includes mw-001 and confirming the returned slot is
    # different from mw-001 OR is None.
    from datetime import datetime as _dt
    now = _dt(2026, 6, 14, 0, 0, 0)
    suggestion = next_available_window(
        links_to_touch=(target_link,), days_ahead=2, now=now,
    )
    if suggestion is not None:
        assert suggestion.window_id != "mw-001"


def test_two_person_required_on_premium_tier(real_service_id: str) -> None:
    """svc-000000 is a premium-tier service — bandwidth upgrade options
    must surface requires_two_person_approval=True (premium AND business
    are both gated; standard is not)."""
    from src.agents.postsales.change_options import _two_person_required
    s = get_service(real_service_id)
    assert s is not None
    if s.commercial_tier == "premium":
        assert _two_person_required(s) is True
    # Synthetic standard-tier record should NOT be gated.
    from dataclasses import replace
    standard = replace(s, commercial_tier="standard")
    assert _two_person_required(standard) is False


def test_router_recognises_postsales_keywords() -> None:
    """The orchestrator's NL router should route 'upgrade' / 'migrate' /
    'swap' prompts to postsales."""
    from src.agents.orchestrator.nl_router import route
    from src.agents.registry import discover_agents

    reg = discover_agents()
    for phrase in (
        "Upgrade customer X to 25G",
        "Migrate svc-001 off Telia",
        "Swap the path for svc-002",
    ):
        decision = route(phrase, reg)
        names = {i.agent_name for i in decision.intents}
        assert "postsales" in names, f"phrase {phrase!r} did not route to postsales"
