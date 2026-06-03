"""Iter 6.7 HITL + state-machine extension tests.

Covers:
- StateMachine agent-driven transitions (on_agent_completed, on_plan_proposed,
  on_approval_granted, on_approval_denied, on_executing)
- LOW confidence → ESCALATED (NF7.4)
- Approval routes audit + bus-publish on grant / deny
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from src.agents.audit.chain import AuditWriter
from src.common.config import settings
from src.ingest.state_machine import StateMachine
from src.ingest.types import Situation


_AUTH_HEADERS = {"X-Inter-Service-Key": settings.inter_service_key}


def _new_situation(**kwargs: Any) -> Situation:
    return Situation(
        situation_id=kwargs.get("situation_id", "sit-x"),
        status=kwargs.get("status", "ENRICHING"),
        severity="high",
        headline_alarm="interface_down",
        primary_device="edge-par",
        primary_interface="GigE0/0/0",
        alarm_count=1,
        affected_layer="L3",
        detected_at=datetime.now(tz=UTC),
        promotion_history=[],
        evidence=[], metadata={},
    )


# ---- state machine: agent-driven transitions ------------------------


@pytest.mark.fast
def test_high_confidence_promotes() -> None:
    sm = StateMachine()
    sit = _new_situation(status="ENRICHING")
    new_status = sm.on_agent_completed(
        sit, confidence="HIGH", agent_name="troubleshooting", run_id="r-1",
    )
    assert new_status == "PROMOTED"
    assert sit.status == "PROMOTED"
    assert sit.promoted_at is not None
    assert sit.promotion_history[-1]["trigger"].startswith("agent:troubleshooting")


@pytest.mark.fast
def test_medium_confidence_promotes() -> None:
    sm = StateMachine()
    sit = _new_situation(status="ENRICHING")
    assert sm.on_agent_completed(
        sit, confidence="MEDIUM", agent_name="troubleshooting", run_id="r-1",
    ) == "PROMOTED"


@pytest.mark.fast
def test_low_confidence_escalates_per_nf7_4() -> None:
    sm = StateMachine()
    sit = _new_situation(status="ENRICHING")
    new_status = sm.on_agent_completed(
        sit, confidence="LOW", agent_name="troubleshooting", run_id="r-1",
    )
    assert new_status == "ESCALATED"
    assert sit.status == "ESCALATED"


@pytest.mark.fast
def test_no_transition_past_awaiting_approval() -> None:
    sm = StateMachine()
    sit = _new_situation(status="AWAITING_APPROVAL")
    assert sm.on_agent_completed(
        sit, confidence="HIGH", agent_name="t", run_id="r",
    ) is None
    assert sit.status == "AWAITING_APPROVAL"


@pytest.mark.fast
def test_plan_proposed_transitions_to_awaiting_approval() -> None:
    sm = StateMachine()
    sit = _new_situation(status="PROMOTED")
    new_status = sm.on_plan_proposed(sit, plan_id="plan-1", agent_name="troubleshooting")
    assert new_status == "AWAITING_APPROVAL"
    assert sit.status == "AWAITING_APPROVAL"


@pytest.mark.fast
def test_approval_grant_transitions_to_approved() -> None:
    sm = StateMachine()
    sit = _new_situation(status="AWAITING_APPROVAL")
    new_status = sm.on_approval_granted(sit, plan_id="plan-1", actor="op-1")
    assert new_status == "APPROVED"
    assert sit.status == "APPROVED"


@pytest.mark.fast
def test_approval_deny_transitions_to_escalated() -> None:
    sm = StateMachine()
    sit = _new_situation(status="AWAITING_APPROVAL")
    new_status = sm.on_approval_denied(
        sit, plan_id="plan-1", actor="op-1", reason="risk too high",
    )
    assert new_status == "ESCALATED"
    assert sit.status == "ESCALATED"
    assert sit.promotion_history[-1]["reason"] == "risk too high"


@pytest.mark.fast
def test_executing_transitions_from_approved() -> None:
    sm = StateMachine()
    sit = _new_situation(status="APPROVED")
    new_status = sm.on_executing(sit, plan_id="plan-1")
    assert new_status == "EXECUTING"
    assert sit.status == "EXECUTING"


# ---- approval routes ------------------------------------------------


def _build_test_client(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> tuple[TestClient, AuditWriter, list[tuple[str, dict[str, Any]]]]:
    """Build a TestClient for the agents app with isolated audit + a fake
    NAPI backend that records every grant/deny call."""
    writer = AuditWriter(db_path=tmp_path / "audit.db")
    # Patch the audit writer in every module that resolves it lazily.
    import src.agents.approval.routes as _routes
    monkeypatch.setattr(_routes, "get_writer", lambda: writer)
    import src.agents.orchestrator.dispatcher as _disp
    monkeypatch.setattr(_disp, "get_writer", lambda: writer)

    napi_calls: list[tuple[str, dict[str, Any]]] = []

    class _FakeNAPI:
        is_closed = False

        async def post(self, url: str, json: dict[str, Any] | None = None) -> httpx.Response:
            napi_calls.append((url, json or {}))
            return httpx.Response(
                200, json={"plan_id": json.get("plan_id") if json else None},
                request=httpx.Request("POST", "http://test"),
            )

        async def aclose(self) -> None:
            self.is_closed = True

    monkeypatch.setattr(_routes, "get_napi_client", lambda: _FakeNAPI())
    # Reset bus singleton so handler counts are fresh.
    from src.agents.orchestrator import reset_bus
    reset_bus()
    from src.agents.main import app
    return TestClient(app), writer, napi_calls


@pytest.mark.fast
def test_approval_grant_route_audits_and_calls_napi(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    client, writer, napi_calls = _build_test_client(monkeypatch, tmp_path)
    resp = client.post(
        "/approval/grant",
        json={
            "plan_id": "plan-42",
            "operator": "alice",
            "situation_id": "sit-1",
            "reason": "checked twice",
        },
        headers=_AUTH_HEADERS,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["decision"] == "granted"
    assert napi_calls and napi_calls[0][0] == "/napi/plans/plan-42/approve"

    import sqlite3
    with sqlite3.connect(str(writer._db_path)) as conn:
        types = [
            r[0] for r in conn.execute(
                "SELECT event_type FROM audit_chain ORDER BY seq"
            ).fetchall()
        ]
    assert "APPROVAL_GRANTED" in types
    assert "HUMAN_APPROVAL" in types


@pytest.mark.fast
def test_approval_deny_route_audits_and_calls_napi(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    client, writer, napi_calls = _build_test_client(monkeypatch, tmp_path)
    resp = client.post(
        "/approval/deny",
        json={
            "plan_id": "plan-42", "operator": "bob",
            "reason": "needs change-window",
        },
        headers=_AUTH_HEADERS,
    )
    assert resp.status_code == 200
    assert resp.json()["decision"] == "denied"
    assert napi_calls[0][0] == "/napi/plans/plan-42/deny"

    import sqlite3
    with sqlite3.connect(str(writer._db_path)) as conn:
        types = [
            r[0] for r in conn.execute(
                "SELECT event_type FROM audit_chain ORDER BY seq"
            ).fetchall()
        ]
    assert "APPROVAL_DENIED" in types


@pytest.mark.fast
def test_approval_request_publishes_plan_proposed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    client, writer, _ = _build_test_client(monkeypatch, tmp_path)
    resp = client.post(
        "/approval/request",
        json={
            "plan_id": "plan-7", "agent_name": "troubleshooting",
            "situation_id": "sit-2",
        },
        headers=_AUTH_HEADERS,
    )
    assert resp.status_code == 202

    import sqlite3
    with sqlite3.connect(str(writer._db_path)) as conn:
        types = [
            r[0] for r in conn.execute(
                "SELECT event_type FROM audit_chain ORDER BY seq"
            ).fetchall()
        ]
    assert "APPROVAL_REQUESTED" in types
    assert "PLAN_PROPOSED" in types
