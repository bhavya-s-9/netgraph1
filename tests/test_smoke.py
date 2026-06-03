"""Iter 0 smoke tests.

Confirm:
- Settings load
- Each FastAPI app exposes `/health` and `/ready`
- Audit chain bootstraps + writes + verifies cleanly
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.mark.fast
def test_settings_load() -> None:
    from src.common.config import settings

    assert settings.default_tenant_id
    assert settings.port_sim == 8001
    # ADR-0016: agents shifted +100 to dodge Windows http.sys 8005 reservation.
    assert settings.port_agents == 8105
    assert settings.port_ui == 3030


@pytest.mark.fast
@pytest.mark.parametrize(
    "module_path",
    [
        "src.sim.main",
        "src.ingest.main",
        "src.twin.main",
        "src.napi.main",
        "src.agents.main",
        "src.verdict_oracle.main",
    ],
)
def test_health_endpoint(module_path: str) -> None:
    import importlib

    mod = importlib.import_module(module_path)
    client = TestClient(mod.app)

    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["status"] == "healthy"

    r = client.get("/ready")
    assert r.status_code == 200


@pytest.mark.fast
def test_metrics_endpoint() -> None:
    import importlib

    mod = importlib.import_module("src.sim.main")
    client = TestClient(mod.app)
    resp = client.get("/metrics")
    assert resp.status_code == 200
    assert b"http_requests_total" in resp.content


@pytest.mark.fast
def test_audit_chain_roundtrip(tmp_audit_db) -> None:  # type: ignore[no-untyped-def]
    import asyncio

    from src.agents.audit.chain import AuditEvent, AuditWriter
    from src.agents.audit.verifier import verify

    writer = AuditWriter(db_path=tmp_audit_db)

    async def write_many() -> None:
        for i in range(5):
            await writer.write(
                AuditEvent(
                    event_type="SITUATION_NEW",
                    payload={"i": i},
                    situation_id=f"sit_{i}",
                    agent="test",
                )
            )

    asyncio.run(write_many())
    result = verify(tmp_audit_db)
    assert result.ok
    assert result.total_rows == 5
    assert result.first_break_at_seq is None
