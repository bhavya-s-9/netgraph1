"""Coherence validator tests — the invariants from the audit brief §7.

Every invariant listed in src/audit/coherence.py must be provably enforced.
Each test either (a) mutates state to break the invariant and asserts the
validator reports it, or (b) leaves state coherent and asserts is_healthy.
"""

from __future__ import annotations

import pytest

from src.audit.coherence import CoherenceReport, validate
from src.solver.bootstrap import ensure_bootstrapped, reset_for_tests
from src.solver.capacity_book import book as capacity_book
from src.solver.graph import reset_topology_cache
from src.sim.traffic_state import reset_traffic_state_for_tests


@pytest.fixture()
def fresh_bootstrap():
    """Ensure a clean bootstrap for each test — avoids stale state from
    other tests that mutated the global book / traffic snapshot."""
    reset_topology_cache()
    capacity_book().reset_all()
    reset_traffic_state_for_tests()
    reset_for_tests()
    ensure_bootstrapped()
    yield


def test_healthy_baseline_has_no_errors(fresh_bootstrap):
    """The pristine bootstrap state should raise no ERROR findings.
    Overloaded manifest links are WARN/INFO, not ERROR."""
    r = validate()
    assert r.is_healthy(), (
        f"Expected no ERRORs in baseline, got: "
        f"{[(f.invariant, f.subject, f.message[:80]) for f in r.errors[:5]]}"
    )
    # Non-trivial state must exist — a "healthy" empty report is a bug.
    assert r.n_topology_links > 100
    assert r.n_declared_links > 100
    assert r.n_traffic_links > 100
    assert r.n_services > 100


def test_reports_manifest_overload_warnings(fresh_bootstrap):
    """The current manifest over-books ~500 access links; validator must
    report each as a B3 WARN (not silently swallow the condition)."""
    r = validate()
    b3 = [f for f in r.warns if f.invariant == "B3"]
    assert len(b3) > 100, (
        f"Expected many B3 overload WARNs from the manifest seed, "
        f"got {len(b3)}"
    )


def test_traffic_state_uninitialised_flags_s1():
    """Without bootstrap, traffic state isn't initialised → S1 ERROR."""
    reset_topology_cache()
    capacity_book().reset_all()
    reset_traffic_state_for_tests()
    reset_for_tests()
    # Do NOT call ensure_bootstrapped.
    r = validate()
    assert any(f.invariant == "S1" for f in r.errors), (
        f"Expected S1 error when traffic_state uninitialised, got: "
        f"{[(f.invariant, f.severity) for f in r.findings[:10]]}"
    )


def test_declared_link_not_in_topology_flags_b1(fresh_bootstrap):
    """B1: capacity book declares a link the topology doesn't have."""
    b = capacity_book()
    b.declare_link("PHANTOM-LINK-ID-nowhere-in-topology", 100.0)
    r = validate()
    b1 = [f for f in r.errors if f.invariant == "B1"]
    assert any("PHANTOM-LINK-ID" in (f.subject or "") for f in b1)


def test_report_json_serialisable(fresh_bootstrap):
    import json
    r = validate()
    blob = json.dumps(r.as_dict(), default=str)
    # Round-trip
    parsed = json.loads(blob)
    assert parsed["healthy"] == r.is_healthy()
    assert parsed["counts"]["errors"] == len(r.errors)


def test_coherence_report_helpers():
    r = CoherenceReport()
    r.add("T1", "WARN", "test warning", subject="L1")
    r.add("R3", "ERROR", "test error", subject="L2")
    r.add("R3", "INFO", "test info")
    assert len(r.errors) == 1
    assert len(r.warns) == 1
    assert len(r.infos) == 1
    assert r.is_healthy() is False
    r2 = CoherenceReport()
    assert r2.is_healthy() is True
