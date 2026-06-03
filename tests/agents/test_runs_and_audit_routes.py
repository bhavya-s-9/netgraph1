"""Iter 7.8 — /agents/runs + /agents/audit/* endpoint tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from src.agents.audit.chain import AuditEvent, AuditWriter
from src.common.config import settings

_AUTH = {"X-Inter-Service-Key": settings.inter_service_key}


def _build_client(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> tuple[TestClient, AuditWriter]:
    """Point every audit-touching module at an isolated SQLite DB."""
    db = tmp_path / "audit.db"
    writer = AuditWriter(db_path=db)

    import src.agents.audit.chain as _chain
    monkeypatch.setattr(_chain, "DEFAULT_DB_PATH", db)
    import src.agents.audit.verifier as _ver
    monkeypatch.setattr(_ver, "DEFAULT_DB_PATH", db)
    import src.agents.runs.routes as _runs
    monkeypatch.setattr(_runs, "DEFAULT_DB_PATH", db)

    from src.agents.orchestrator import reset_bus, reset_registry
    reset_bus()
    reset_registry()

    from src.agents.main import app
    return TestClient(app), writer


async def _seed_run(
    writer: AuditWriter,
    *,
    run_id: str,
    agent: str,
    situation_id: str,
    status: str = "ok",
) -> None:
    """Emit AGENT_STARTED + LLM_CALL + DIAGNOSIS_EMITTED + AGENT_COMPLETED
    for one run."""
    await writer.write(AuditEvent(
        event_type="AGENT_STARTED", agent=agent, situation_id=situation_id,
        payload={"run_id": run_id, "scope_devices": ["edge-par"]},
    ))
    await writer.write(AuditEvent(
        event_type="LLM_CALL", agent=agent, situation_id=situation_id,
        payload={"run_id": run_id, "round": 1, "prompt_tokens": 100,
                 "completion_tokens": 50, "model": "fake"},
    ))
    await writer.write(AuditEvent(
        event_type="TOOL_CALL", agent=agent, situation_id=situation_id,
        payload={"run_id": run_id, "round": 1, "calls": [{"id": "1", "name": "t"}]},
    ))
    await writer.write(AuditEvent(
        event_type="DIAGNOSIS_EMITTED", agent=agent, situation_id=situation_id,
        payload={"run_id": run_id, "markdown_present": True},
    ))
    if status == "ok":
        await writer.write(AuditEvent(
            event_type="AGENT_COMPLETED", agent=agent, situation_id=situation_id,
            payload={"run_id": run_id, "status": "ok", "duration_sec": 1.2},
        ))
    elif status == "timeout":
        await writer.write(AuditEvent(
            event_type="AGENT_TIMEOUT", agent=agent, situation_id=situation_id,
            payload={"run_id": run_id, "timeout_sec": 60},
        ))
    elif status == "error":
        await writer.write(AuditEvent(
            event_type="AGENT_FAILED", agent=agent, situation_id=situation_id,
            payload={"run_id": run_id, "error": "boom"},
        ))


# ---- /agents/audit/verify -------------------------------------------


@pytest.mark.fast
async def test_audit_verify_clean_chain(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    client, writer = _build_client(monkeypatch, tmp_path)
    await _seed_run(writer, run_id="r-1", agent="troubleshooting", situation_id="sit-1")
    resp = client.get("/agents/audit/verify", headers=_AUTH)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    assert body["total_rows"] == 5
    assert body["first_break_at_seq"] is None


@pytest.mark.fast
async def test_audit_verify_detects_tampering(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    client, writer = _build_client(monkeypatch, tmp_path)
    await _seed_run(writer, run_id="r-1", agent="troubleshooting", situation_id="sit-1")
    # Tamper with the payload of seq 3 directly in SQLite.
    import sqlite3
    with sqlite3.connect(str(writer._db_path)) as conn:
        conn.execute(
            "UPDATE audit_chain SET payload = ? WHERE seq = ?",
            ('{"tampered": true}', 3),
        )
        conn.commit()
    resp = client.get("/agents/audit/verify", headers=_AUTH)
    body = resp.json()
    assert body["ok"] is False
    assert body["first_break_at_seq"] == 3


# ---- /agents/audit/events -------------------------------------------


@pytest.mark.fast
async def test_audit_events_paginated(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    client, writer = _build_client(monkeypatch, tmp_path)
    await _seed_run(writer, run_id="r-1", agent="troubleshooting", situation_id="sit-1")
    await _seed_run(writer, run_id="r-2", agent="planning", situation_id="sit-2")
    resp = client.get("/agents/audit/events?limit=4", headers=_AUTH)
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 4
    assert body["next_before_seq"] is not None
    # Page 2.
    resp2 = client.get(
        f"/agents/audit/events?limit=4&before_seq={body['next_before_seq']}",
        headers=_AUTH,
    )
    items_set = {it["seq"] for it in resp2.json()["items"]}
    assert items_set.isdisjoint({it["seq"] for it in body["items"]})


@pytest.mark.fast
async def test_audit_events_filter_by_situation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    client, writer = _build_client(monkeypatch, tmp_path)
    await _seed_run(writer, run_id="r-1", agent="troubleshooting", situation_id="sit-A")
    await _seed_run(writer, run_id="r-2", agent="planning", situation_id="sit-B")
    resp = client.get("/agents/audit/events?situation_id=sit-A", headers=_AUTH)
    items = resp.json()["items"]
    assert items and all(it["situation_id"] == "sit-A" for it in items)


# ---- /agents/runs ----------------------------------------------------


@pytest.mark.fast
async def test_list_runs_returns_summary_per_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    client, writer = _build_client(monkeypatch, tmp_path)
    await _seed_run(writer, run_id="r-ok", agent="troubleshooting", situation_id="sit-1")
    await _seed_run(writer, run_id="r-t",  agent="planning",       situation_id="sit-2",
                    status="timeout")
    resp = client.get("/agents/runs", headers=_AUTH)
    body = resp.json()
    statuses = {r["status"] for r in body["items"]}
    assert statuses == {"ok", "timeout"}
    run_ids = {r["run_id"] for r in body["items"]}
    assert run_ids == {"r-ok", "r-t"}


@pytest.mark.fast
async def test_list_runs_filter_by_status(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    client, writer = _build_client(monkeypatch, tmp_path)
    await _seed_run(writer, run_id="r-ok",  agent="t", situation_id="s",  status="ok")
    await _seed_run(writer, run_id="r-err", agent="t", situation_id="s",  status="error")
    resp = client.get("/agents/runs?status=error", headers=_AUTH)
    items = resp.json()["items"]
    assert len(items) == 1
    assert items[0]["run_id"] == "r-err"


@pytest.mark.fast
async def test_list_runs_filter_by_agent(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    client, writer = _build_client(monkeypatch, tmp_path)
    await _seed_run(writer, run_id="r-tr", agent="troubleshooting", situation_id="s")
    await _seed_run(writer, run_id="r-pl", agent="planning",       situation_id="s")
    resp = client.get("/agents/runs?agent=troubleshooting", headers=_AUTH)
    items = resp.json()["items"]
    assert len(items) == 1
    assert items[0]["run_id"] == "r-tr"


# ---- /agents/runs/{run_id} ------------------------------------------


@pytest.mark.fast
async def test_get_run_returns_summary_and_timeline(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    client, writer = _build_client(monkeypatch, tmp_path)
    await _seed_run(writer, run_id="r-x", agent="troubleshooting", situation_id="sit-1")
    resp = client.get("/agents/runs/r-x", headers=_AUTH)
    body = resp.json()
    summary = body["summary"]
    assert summary["run_id"] == "r-x"
    assert summary["agent"] == "troubleshooting"
    assert summary["status"] == "ok"
    assert summary["rounds"] == 1
    assert summary["tool_calls"] == 1
    assert summary["prompt_tokens"] == 100
    assert summary["completion_tokens"] == 50
    assert summary["markdown_present"] is True
    types = {e["event_type"] for e in body["events"]}
    assert types == {
        "AGENT_STARTED", "LLM_CALL", "TOOL_CALL", "DIAGNOSIS_EMITTED",
        "AGENT_COMPLETED",
    }


@pytest.mark.fast
async def test_get_run_404_on_unknown(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    client, _ = _build_client(monkeypatch, tmp_path)
    resp = client.get("/agents/runs/r-nope", headers=_AUTH)
    assert resp.status_code == 404
