"""Iter 14 G3 trust-metrics tests.

Drives a temp SQLite audit DB, writes synthetic events, asserts the
six signals come out right. No live agents / Postgres / Neo4j.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from src.agents.audit.chain import AuditEvent, AuditWriter, DEFAULT_DB_PATH
from src.agents.trust.metrics import (
    CALIBRATION_SAMPLE_FLOOR,
    WINDOW_30D_SEC,
    compute_trust_metrics,
)


@pytest.fixture()
def empty_chain(tmp_path: Path) -> Path:
    """An audit DB with the schema applied but no rows."""
    db_path = tmp_path / "audit.db"
    AuditWriter(db_path=db_path)  # bootstraps schema
    return db_path


@pytest.fixture()
def populated_chain(tmp_path: Path) -> Path:
    """An audit DB seeded with a deterministic mix of events used by
    every rate / verifier test below."""
    db_path = tmp_path / "audit.db"
    writer = AuditWriter(db_path=db_path)

    async def _seed() -> None:
        # 8 NAPI_GRADED: 7 passed, 1 failed → 87.5%.
        for i in range(7):
            await writer.write(AuditEvent(
                event_type="NAPI_GRADED",
                payload={"passed": True, "plan_id": f"plan-{i}"},
            ))
        await writer.write(AuditEvent(
            event_type="NAPI_GRADED",
            payload={"passed": False, "plan_id": "plan-bad"},
        ))
        # SAFETY: 2 overrides / 20 checks → 10%.
        for _ in range(20):
            await writer.write(AuditEvent(
                event_type="SAFETY_CHECK",
                payload={"rule": "no_intra_region_isolation"},
            ))
        for _ in range(2):
            await writer.write(AuditEvent(
                event_type="SAFETY_OVERRIDE",
                payload={"rule": "no_intra_region_isolation",
                         "operator": "charu"},
            ))
        # ROLLBACK: 1 rollback / 10 executed → 10%.
        for _ in range(10):
            await writer.write(AuditEvent(
                event_type="NAPI_EXECUTED",
                payload={"plan_id": "p"},
            ))
        await writer.write(AuditEvent(
            event_type="ROLLBACK",
            payload={"plan_id": "p"},
        ))
    asyncio.run(_seed())
    return db_path


# ===========================================================================
# Empty-state behaviour
# ===========================================================================


@pytest.mark.fast
def test_empty_chain_returns_safe_defaults(empty_chain: Path) -> None:
    metrics = compute_trust_metrics(db_path=empty_chain)
    # All rates have zero denominators → rate_pct is None (not 0).
    assert metrics.napi_confirm_rate.denominator == 0
    assert metrics.napi_confirm_rate.rate_pct is None
    assert metrics.override_rate.rate_pct is None
    assert metrics.rollback_rate.rate_pct is None
    # Calibration must surface insufficient-data.
    assert metrics.impact_calibration.status == "insufficient_data"
    # Empty chain is integrity-clean.
    assert metrics.audit_chain.ok is True
    assert metrics.audit_chain.total_rows == 0


@pytest.mark.fast
def test_missing_db_path_does_not_raise(tmp_path: Path) -> None:
    """First-deploy scenario: no audit DB on disk yet."""
    metrics = compute_trust_metrics(db_path=tmp_path / "does_not_exist.db")
    assert metrics.napi_confirm_rate.denominator == 0
    assert metrics.audit_chain.ok is True
    assert metrics.audit_chain.total_rows == 0
    assert metrics.model_card.model_id != ""


# ===========================================================================
# Rate computations
# ===========================================================================


@pytest.mark.fast
def test_napi_confirm_rate_counts_passed(populated_chain: Path) -> None:
    metrics = compute_trust_metrics(db_path=populated_chain)
    # 7/8 = 87.5%.
    assert metrics.napi_confirm_rate.numerator == 7
    assert metrics.napi_confirm_rate.denominator == 8
    assert metrics.napi_confirm_rate.rate_pct == 87.5


@pytest.mark.fast
def test_override_rate(populated_chain: Path) -> None:
    metrics = compute_trust_metrics(db_path=populated_chain)
    assert metrics.override_rate.numerator == 2
    assert metrics.override_rate.denominator == 20
    assert metrics.override_rate.rate_pct == 10.0


@pytest.mark.fast
def test_rollback_rate(populated_chain: Path) -> None:
    metrics = compute_trust_metrics(db_path=populated_chain)
    assert metrics.rollback_rate.numerator == 1
    assert metrics.rollback_rate.denominator == 10
    assert metrics.rollback_rate.rate_pct == 10.0


# ===========================================================================
# Window filter
# ===========================================================================


@pytest.mark.fast
def test_events_outside_30d_window_excluded(tmp_path: Path) -> None:
    """An old NAPI_GRADED outside the 30-day window must not change
    the rate."""
    db_path = tmp_path / "audit.db"
    writer = AuditWriter(db_path=db_path)
    long_ago = datetime.now(tz=UTC) - timedelta(days=60)

    async def _seed() -> None:
        # In-window: 1 pass, 1 fail → 50%.
        await writer.write(AuditEvent(
            event_type="NAPI_GRADED", payload={"passed": True},
        ))
        await writer.write(AuditEvent(
            event_type="NAPI_GRADED", payload={"passed": False},
        ))
        # Out-of-window: a forced past timestamp.
        await writer.write(AuditEvent(
            event_type="NAPI_GRADED", payload={"passed": True},
            recorded_at=long_ago,
        ))
    asyncio.run(_seed())

    metrics = compute_trust_metrics(db_path=db_path)
    assert metrics.napi_confirm_rate.denominator == 2
    assert metrics.napi_confirm_rate.rate_pct == 50.0


# ===========================================================================
# Calibration sample floor
# ===========================================================================


@pytest.mark.fast
def test_calibration_below_floor_is_insufficient(tmp_path: Path) -> None:
    db_path = tmp_path / "audit.db"
    writer = AuditWriter(db_path=db_path)

    async def _seed() -> None:
        # Half the floor → still insufficient.
        for _ in range(CALIBRATION_SAMPLE_FLOOR // 2):
            await writer.write(AuditEvent(
                event_type="AGENT_PREDICTION",
                payload={"predicted_customers": 5},
            ))
    asyncio.run(_seed())

    metrics = compute_trust_metrics(db_path=db_path)
    assert metrics.impact_calibration.status == "insufficient_data"
    assert metrics.impact_calibration.score is None


# ===========================================================================
# Audit-chain verifier integration
# ===========================================================================


@pytest.mark.fast
def test_clean_chain_passes_verifier(populated_chain: Path) -> None:
    metrics = compute_trust_metrics(db_path=populated_chain)
    assert metrics.audit_chain.ok is True
    assert metrics.audit_chain.total_rows > 0
    assert metrics.audit_chain.first_break_at_seq is None


@pytest.mark.fast
def test_tampered_chain_flips_to_broken(populated_chain: Path) -> None:
    """Mutate one row's payload directly; verifier must catch it."""
    with sqlite3.connect(str(populated_chain)) as conn:
        conn.execute(
            "UPDATE audit_chain SET payload = ? WHERE seq = 3",
            (json.dumps({"tampered": True}),),
        )
    metrics = compute_trust_metrics(db_path=populated_chain)
    assert metrics.audit_chain.ok is False
    assert metrics.audit_chain.first_break_at_seq is not None


# ===========================================================================
# Model card surfacing
# ===========================================================================


@pytest.mark.fast
def test_model_card_surfaced(populated_chain: Path) -> None:
    """The repo ships a model card; the snapshot must surface it."""
    metrics = compute_trust_metrics(db_path=populated_chain)
    card = metrics.model_card
    # gpt-oss-120b is the canonical model per settings.llm_model.
    assert card.model_id == "gpt-oss-120b"
    assert card.eval_status in ("current", "stale", "missing")


# ===========================================================================
# Response shape
# ===========================================================================


@pytest.mark.fast
def test_to_dict_matches_panel_field_names(populated_chain: Path) -> None:
    """Pin the response shape so Iter 13's TrustPanel can swap MOCK_TRUST
    for the live endpoint without re-typing."""
    metrics = compute_trust_metrics(db_path=populated_chain)
    out = metrics.to_dict()
    assert set(out.keys()) == {
        "napi_confirm_rate", "override_rate", "rollback_rate",
        "impact_calibration", "audit_chain", "model_card", "computed_at",
    }
    assert {"rate_pct", "numerator", "denominator", "window_days", "name"} <= (
        set(out["napi_confirm_rate"].keys())
    )
    assert {"ok", "total_rows", "first_break_at_seq", "verified_at"} == (
        set(out["audit_chain"].keys())
    )
    assert {"model_id", "model_family", "last_evaluated_at",
            "eval_status", "url", "notes"} == set(out["model_card"].keys())
