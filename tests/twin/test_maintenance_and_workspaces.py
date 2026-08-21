"""Maintenance window store + DealWorkspace tests."""

from __future__ import annotations

from datetime import datetime, timedelta

from src.twin.store.maintenance import (
    active_windows,
    all_windows,
    device_under_maintenance,
    upcoming_windows,
)
from src.twin.store.workspaces import (
    add_contributor,
    attach_artifact,
    create,
    get,
    list_for_customer,
    reset_store,
    set_status,
)


# ---- Maintenance ----

def test_maintenance_load() -> None:
    windows = all_windows()
    assert len(windows) >= 20


def test_completed_windows_exist_for_history() -> None:
    completed = [w for w in all_windows() if w.status == "completed"]
    assert len(completed) >= 2


def test_active_windows_filter() -> None:
    # No window covers a far-past timestamp.
    far_past = datetime(1990, 1, 1)
    assert active_windows(far_past) == ()


def test_upcoming_windows_returns_scheduled() -> None:
    # Pick a moment inside our seed range.
    moment = datetime(2026, 6, 10, 0, 0, 0)
    upcoming = upcoming_windows(moment, days_ahead=14)
    assert len(upcoming) >= 3


def test_device_under_maintenance_none() -> None:
    # PAR-PE-99 doesn't exist in any window.
    moment = datetime(2026, 6, 15, 4, 0, 0)
    assert device_under_maintenance("PAR-PE-99", moment) is None


# ---- Workspaces ----

def test_create_workspace() -> None:
    reset_store()
    ws = create("ws-001", "Acme Q3 deal", "cust-001", "marie")
    assert ws.status == "draft"
    assert "marie" in ws.contributors
    assert len(ws.audit_log) == 1


def test_add_contributor() -> None:
    reset_store()
    create("ws-002", "Beta deal", "cust-002", "marie")
    add_contributor("ws-002", "marie", "pierre")
    ws = get("ws-002")
    assert "pierre" in ws.contributors
    assert ws.version == 2


def test_attach_artifact_increments_version() -> None:
    reset_store()
    create("ws-003", "Gamma deal", "cust-003", "marie")
    attach_artifact("ws-003", "marie", "quote-Q-001")
    ws = get("ws-003")
    assert "quote-Q-001" in ws.artifacts
    assert ws.version == 2


def test_status_transition() -> None:
    reset_store()
    create("ws-004", "Delta deal", "cust-004", "marie")
    set_status("ws-004", "marie", "in_review")
    ws = get("ws-004")
    assert ws.status == "in_review"
    set_status("ws-004", "marie", "approved")
    assert get("ws-004").status == "approved"


def test_list_for_customer() -> None:
    reset_store()
    create("ws-005", "Eps deal", "cust-005", "marie")
    create("ws-006", "Eps deal #2", "cust-005", "pierre")
    create("ws-007", "Other", "cust-006", "marie")
    matches = list_for_customer("cust-005")
    assert len(matches) == 2


def test_audit_log_records_all_actions() -> None:
    reset_store()
    create("ws-008", "Zeta deal", "cust-008", "marie")
    add_contributor("ws-008", "marie", "pierre")
    attach_artifact("ws-008", "pierre", "quote-001")
    set_status("ws-008", "pierre", "in_review")
    ws = get("ws-008")
    actions = [e.action for e in ws.audit_log]
    assert actions == ["created", "add_contributor", "attach_artifact", "set_status"]
