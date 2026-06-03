"""Shared pytest fixtures.

Iter 0: env defaults + a tmp-audit-DB fixture. Later iterations layer on
testcontainers fixtures for Postgres + Neo4j (`docs_netgraph/09-testing_strategy.md`).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def _env_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure tests run with predictable env values."""
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    monkeypatch.setenv("LOG_FORMAT", "text")
    monkeypatch.setenv("SINGLE_TENANT_MODE", "true")
    monkeypatch.setenv(
        "DEFAULT_TENANT_ID", "00000000-0000-0000-0000-000000000001"
    )
    # Smoke tests should not trigger sim's expensive bootstrap.
    monkeypatch.setenv("SIM_AUTOSTART", "0")
    monkeypatch.setenv("SIM_EMITTER_ENABLED", "0")


@pytest.fixture
def tmp_audit_db(tmp_path: Path) -> Path:
    """Provide an isolated audit SQLite file per test.

    tmp_path cleanup handled by pytest; we skip early unlink to avoid Windows
    file-handle races with SQLite WAL.
    """
    return tmp_path / "audit.db"
