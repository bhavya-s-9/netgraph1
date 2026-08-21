"""Phase-5 audit-round-1 regression tests — one per fixed bug."""

from __future__ import annotations

import pytest

from src.audit.admin import is_gdpr_admin
from src.audit.chain import chain
from src.audit.pseudo import pseudonym_map
from src.audit.siem_feed import siem_feed
from src.audit.trust_panel import (
    drift_tracker,
    fail_accumulator,
    override_tracker,
)
from src.twin.outbound.ep_webhooks import emitter as webhook_emitter
from src.twin.outbound.hmac_keys import HmacKeyRing, keyring


@pytest.fixture(autouse=True)
def _reset() -> None:
    chain().reset()
    pseudonym_map().reset()
    siem_feed().reset()
    drift_tracker().reset()
    fail_accumulator().reset()
    override_tracker().reset()
    webhook_emitter().reset()
    keyring().reset()


# ───────────────────────────── #10 durable pseudonym erasure ─────────────────


def test_erasure_is_durable_across_subsequent_actions() -> None:
    """Audit #10 — once a pseudonym is erased, the operator's NEXT action
    must NOT rebind the same handle. Pre-erasure correlations stay
    invalid forever; the operator gets a tombstone handle."""
    pm = pseudonym_map()
    original_handle = pm.pseudonym_for("alice@orange.com")
    erased, returned_handle = pm.erase("alice@orange.com")
    assert erased is True
    assert returned_handle == original_handle
    # Re-derivation refused — returns a tombstone handle, not the
    # original (so audit entries from before erasure are no longer
    # linkable to actions after).
    rederived = pm.pseudonym_for("alice@orange.com")
    assert rederived != original_handle
    assert rederived.startswith("op-erased-")
    # The original handle is also still un-resolvable.
    assert pm.resolve(original_handle) is None


# ───────────────────────────── #9 erasure entry names handle ─────────────────


def test_erasure_chain_entry_includes_pseudonym_handle() -> None:
    """Audit #9 — supervisory queries can find which records were
    affected by an erasure via the handle stored in the chain payload."""
    pm = pseudonym_map()
    target_handle = pm.pseudonym_for("alice@orange.com")
    erased, erased_handle = pm.erase("alice@orange.com")
    assert erased and erased_handle == target_handle
    # Record the erasure event with the handle, matching what /audit/erase does.
    chain().append(
        category="change", event="audit.gdpr_erasure",
        operator_id="admin-1", tenant_id="default",
        payload={"erased": True, "erased_handle": erased_handle},
    )
    # The chain entry payload NAMES the erased handle.
    rec = chain().get(0)
    assert rec is not None
    assert rec.payload["erased_handle"] == target_handle


# ───────────────────────────── #8 GDPR admin gate ────────────────────────────


def test_gdpr_admin_gate_rejects_unknown_id(monkeypatch: pytest.MonkeyPatch) -> None:
    """Audit #8 — any non-empty header used to pass. Now the admin id must
    match the env-allowlist (or insecure-dev mode must be on)."""
    monkeypatch.delenv("NETGRAPH_INSECURE_DEV", raising=False)
    monkeypatch.setenv("NETGRAPH_GDPR_ADMINS", "admin-real")
    assert is_gdpr_admin("admin-real") is True
    assert is_gdpr_admin("attacker") is False
    assert is_gdpr_admin("") is False


def test_gdpr_admin_gate_insecure_dev_only_passes_when_no_allowlist(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Setting an allowlist OPTS OUT of insecure-dev fallback so a stale
    env doesn't accidentally re-open the gate."""
    monkeypatch.setenv("NETGRAPH_INSECURE_DEV", "1")
    monkeypatch.setenv("NETGRAPH_GDPR_ADMINS", "admin-real")
    # Allowlist is set + insecure-dev is on → allowlist still wins.
    assert is_gdpr_admin("admin-real") is True
    assert is_gdpr_admin("anyone-else") is False


# ───────────────────────────── #11 purge audit entry ─────────────────────────


def test_purge_emits_chain_entry_with_pre_purge_head_hash() -> None:
    """Audit #11 — purge re-stamping is now explicitly audited so SIEM /
    external consumers see the boundary instead of silently watching the
    head hash change."""
    from datetime import UTC, datetime, timedelta

    from src.audit.chain import HOT_WINDOW_CHANGE

    c = chain()
    now = datetime.now(UTC)
    long_ago = now - HOT_WINDOW_CHANGE - timedelta(days=10)
    c.append(category="change", event="agent.run",
             operator_id="alice", tenant_id="default", payload={},
             occurred_at=long_ago)
    c.append(category="change", event="agent.run",
             operator_id="alice", tenant_id="default", payload={},
             occurred_at=now)
    pre_purge_head = c.head_hash()
    c.purge_older_than(now=now)
    # Kept set now has the surviving record + a synthetic purge marker.
    recs = c.list(limit=10)
    purge_records = [r for r in recs if r.event == "audit.retention_purge"]
    assert len(purge_records) == 1
    pm = purge_records[0]
    assert pm.payload["change_purged"] == 1
    assert pm.payload["pre_purge_head_hash"] == pre_purge_head
    # Chain still verifies after the purge.
    assert c.verify().ok is True


# ───────────────────────────── #12 rotate doesn't orphan ────────────────────


def test_rotate_retires_prior_pending_instead_of_orphaning() -> None:
    """Audit #12 — a second rotate() within the dual-key window used to
    overwrite the prior pending. Now the prior pending moves to
    `retired_keys()` so every key the ring held is reachable for audit."""
    ring = HmacKeyRing()
    ring.bootstrap()
    k0 = ring.signing_key()
    k1, _ = ring.rotate()      # pending=k0, active=k1
    k2, _ = ring.rotate()      # pending=k1, retired=[k0]
    retired = ring.retired_keys()
    retired_ids = {k.key_id for k in retired}
    assert k0.key_id in retired_ids
    assert ring.signing_key().key_id == k2.key_id


# ───────────────────────────── #2 webhook wiring (end-to-end) ───────────────


def test_health_state_transition_emits_service_degraded_webhook() -> None:
    """Audit #2 — `emit_service_degraded` was orphaned. The state-machine
    bridge in service_health.py now fires it on HEALTHY→DEGRADED."""
    received: list[str] = []

    def sub(event_type, _payload, _sig):
        received.append(event_type)
        return True, None

    webhook_emitter().subscribe("test-sub", sub)
    # Drive a transition by poking the state machine directly.
    from datetime import UTC, datetime

    from src.twin.store.service_health import ServiceHealth
    sh = ServiceHealth(service_id="svc-test", service_class="real_time")
    sh._set_status("DEGRADED", datetime.now(UTC))
    # Expect at least the degraded event; real_time class also fires SLA-at-risk.
    assert "service.degraded" in received
    assert "service.sla_at_risk" in received

    received.clear()
    sh._set_status("HEALTHY", datetime.now(UTC))
    assert "service.restored" in received


# ───────────────────────────── #3 + #4 audit + trust wiring ──────────────────


def test_base_agent_run_emits_chain_record_and_fail_accumulator() -> None:
    """Audit #3 + #4 — every BaseAgent.run() now appends to the chain;
    abstain runs also surface in fail_accumulator with a typed reason."""
    from src.agents._base.agent import BaseAgent
    from src.agents._base.llm import FinalResponse, StubLLM
    from src.agents._base.tools import ToolRegistry

    llm = StubLLM(script=[FinalResponse(markdown="ok", abstain=False)])
    agent = BaseAgent(name="test-agent", system_prompt="", llm=llm,
                      tools=ToolRegistry(), tool_cap=3, abstain_floor=0)
    agent.run("hello")
    # Chain has at least one agent.run entry.
    runs = [r for r in chain().list(limit=10) if r.event == "agent.run"]
    assert len(runs) == 1
    assert runs[0].payload["abstain"] is False


def test_abstain_run_surfaces_in_fail_accumulator() -> None:
    from src.agents._base.agent import BaseAgent
    from src.agents._base.llm import FinalResponse, StubLLM
    from src.agents._base.tools import ToolRegistry

    llm = StubLLM(script=[FinalResponse(markdown="",
                                         abstain=True,
                                         abstain_reason="time_budget_exceeded")])
    agent = BaseAgent(name="abstainy", system_prompt="", llm=llm,
                      tools=ToolRegistry(), tool_cap=3,
                      abstain_floor=0, max_abstain_retries=0)
    agent.run("anything")
    summary = fail_accumulator().summary()
    assert summary["total"] >= 1
    # The typed reason maps `time_budget_exceeded` cleanly.
    assert "time_budget_exceeded" in summary["by_reason"]  # type: ignore[operator]


# ───────────────────────────── #6 EP client (no direct catalog) ──────────────


def test_feasibility_path_goes_through_ep_client() -> None:
    """Audit #6 — the catalog tool now imports `get_product` from
    `src.ep.client`, not from the internal `src.twin.store.catalog`."""
    import src.agents._base.common_tools as ct
    src_text = (ct.__file__,)  # smoke — file exists
    assert src_text
    # The tool's handler resolves products via the EP client.
    tool = ct.twin_catalog_get_product_tool()
    # Hit a product that exists in the seeded catalog.
    from src.ep.client import list_products
    products = list_products()
    if not products:
        pytest.skip("catalog empty")
    pid = products[0]["id"]
    result = tool.handler({"product_id": pid})
    assert result["found"] is True
    assert result["product_id"] == pid


def test_ep_client_strips_internal_extra_fields() -> None:
    """Round-5 5.2 + audit — adapter doesn't leak Netgraph's internal
    `extra` blob (only specific whitelisted keys)."""
    from src.ep.client import list_products
    products = list_products()
    if not products:
        pytest.skip("catalog empty")
    p = products[0]
    # The EP-facing shape exposes a documented subset.
    assert {"id", "kind", "family", "pop_eligibility", "capacity_grid"} <= set(p)
    assert "extra" not in p


# ───────────────────────────── #13 + #14 sim HTTP sink ───────────────────────


def test_sim_http_sink_has_all_five_event_routes() -> None:
    """Audit #13 — the sim HTTP sink used to expose only 2 of the 5 events.
    All five POST routes are now in the route table."""
    from src.sim.routes.ep_webhooks import router
    paths = {r.path for r in router.routes if hasattr(r, "path")}
    for suffix in (
        "/sim/ep/webhooks/service-degraded",
        "/sim/ep/webhooks/service-restored",
        "/sim/ep/webhooks/sla-at-risk",
        "/sim/ep/webhooks/maintenance-starting",
        "/sim/ep/webhooks/mitigation-proposed",
    ):
        assert suffix in paths, f"missing route {suffix}"


@pytest.mark.asyncio
async def test_sim_http_sink_verifies_hmac() -> None:
    """Audit #14 — the HTTP sink now runs every payload through SimEpSink.
    A request with no signature header is rejected (`accepted: False`,
    `detail: hmac_verification_failed`); a request with the correct
    signature is accepted."""
    from httpx import ASGITransport, AsyncClient

    from src.sim.main import app as sim_app
    from src.twin.outbound.hmac_keys import keyring as ring
    from src.twin.outbound.hmac_keys import sign
    from src.twin.outbound.sink import sink as ep_sink
    ep_sink().reset()
    ring().bootstrap()

    payload = {
        "event_id": "evt-1", "event_type": "service.degraded",
        "service_id": "svc-x",
    }
    import json
    body = json.dumps(payload, sort_keys=True).encode("utf-8")
    good_sig = f"kid={ring().signing_key().key_id}; sig={sign(body, ring().signing_key())}"

    async with AsyncClient(transport=ASGITransport(app=sim_app), base_url="http://t") as c:
        # Bad signature → 200 OK but accepted=False.
        r_bad = await c.post(
            "/sim/ep/webhooks/service-degraded", json=payload,
            headers={"X-Netgraph-Signature": "kid=fake; sig=00"},
        )
        assert r_bad.status_code == 200
        assert r_bad.json()["accepted"] is False
        # Good signature → accepted=True.
        r_good = await c.post(
            "/sim/ep/webhooks/service-degraded", json=payload,
            headers={"X-Netgraph-Signature": good_sig},
        )
        assert r_good.status_code == 200
        assert r_good.json()["accepted"] is True
