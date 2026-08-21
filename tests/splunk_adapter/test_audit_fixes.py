"""Tests for the post-Phase-1 audit fixes — Splunk Adapter side."""

from __future__ import annotations

import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.splunk_adapter import dedup as dedup_mod
from src.splunk_adapter.auth import AuthMisconfigured, assert_auth_configured
from src.splunk_adapter.dedup import (
    DEFAULT_PORT_CAP,
    TieredDedup,
    _code_family,
    _is_clear,
)
from src.splunk_adapter.models import TwinEvent
from src.splunk_adapter.queue import BoundedEventQueue
from src.twin.store.events import EventBus


def _event(
    code: str = "INTERFACE_DOWN",
    severity: str = "error",
    message: str = "",
    site: str = "PAR",
    category: str = "interface",
    device: str = "PAR-PE_VPN-01",
    interface: str = "GigabitEthernet0/0/1",
    composite: bool = False,
) -> TwinEvent:
    return TwinEvent(
        occurred_at=datetime.now(UTC),
        source="splunk_webhook",
        sourcetype="cisco:ios:syslog",
        device=device,
        site=site,
        interface=interface,
        severity=severity,  # type: ignore[arg-type]
        code=code,
        category=category,  # type: ignore[arg-type]
        message=message,
        composite=composite,
    )


# ──────────────────────────── #3 broader clear detection ────────────────────────


def test_clear_detection_recognises_message_tail() -> None:
    """LINEPROTO-5-UPDOWN ... up should be detected as a clear, not just
    suffix-coded events."""
    ev = _event(code="LINEPROTO_UPDOWN", severity="notice",
                message="Line protocol on Interface GigabitEthernet0/0/1, changed state to up")
    assert _is_clear(ev) is True


def test_clear_detection_recognises_resolved_suffix() -> None:
    assert _is_clear(_event(code="MPLS_LSP_RESOLVED", severity="info")) is True
    assert _is_clear(_event(code="ALARM_CLEARED", severity="notice")) is True


def test_non_clear_is_not_clear() -> None:
    assert _is_clear(_event(code="INTERFACE_DOWN", severity="error")) is False


# ──────────────────────────── #9 finer site-tier key ────────────────────────────


def test_code_family_extracts_prefix() -> None:
    assert _code_family("BGP_NEIGHBOR_DOWN") == "BGP"
    assert _code_family("LACP_BUNDLE_DEGRADED") == "LACP"
    assert _code_family("") == "UNKNOWN"


def test_site_tier_distinguishes_routing_from_optical(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = {"now": 1000.0}
    monkeypatch.setattr(dedup_mod.time, "monotonic", lambda: state["now"])
    d = TieredDedup()
    # Routing event at PAR opens the routing+BGP site cell.
    bgp = _event(code="BGP_NEIGHBOR_DOWN", category="routing", site="PAR")
    state["now"] += 10
    optical = _event(code="OPTICAL_LASER_FAULT", category="optical", site="PAR",
                     device="PAR-P-99", interface="HundredGigE0/0/0/1")
    v1 = d.submit(bgp)
    v2 = d.submit(optical)
    assert v1.duplicate is False
    assert v2.duplicate is False, "code_family split must let unrelated event through"


# ──────────────────────────── #2 LRU eviction ───────────────────────────────────


def test_dedup_port_lru_evicts_oldest(monkeypatch: pytest.MonkeyPatch) -> None:
    state = {"now": 1000.0}
    monkeypatch.setattr(dedup_mod.time, "monotonic", lambda: state["now"])
    d = TieredDedup(port_cap=3, device_cap=DEFAULT_PORT_CAP, site_cap=DEFAULT_PORT_CAP)
    for i in range(5):
        ev = _event(device=f"DEV-{i}", interface=f"GE0/0/{i}", site=f"S{i}",
                    category="interface", code=f"X_{i}")
        d.submit(ev)
        state["now"] += 1
    assert len(d._port_seen) == 3
    assert d.stats.evictions_port == 2


# ──────────────────────────── #1 persistence ────────────────────────────────────


def test_snapshot_roundtrip_preserves_recent_entries(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = {"now": 1000.0}
    monkeypatch.setattr(dedup_mod.time, "monotonic", lambda: state["now"])
    d1 = TieredDedup()
    d1.submit(_event(device="A", code="X"))
    state["now"] += 60
    d1.submit(_event(device="B", code="Y"))
    snap = d1.snapshot()
    path = tmp_path / "dedup.json"
    path.write_text(json.dumps(snap, default=str), encoding="utf-8")
    # Restore in a fresh instance.
    d2 = TieredDedup()
    d2.restore(json.loads(path.read_text(encoding="utf-8")))
    # The recent A,X entry should still be considered a duplicate.
    state["now"] += 1
    v = d2.submit(_event(device="A", code="X"))
    assert v.duplicate is True


def test_snapshot_drops_aged_entries(monkeypatch: pytest.MonkeyPatch) -> None:
    state = {"now": 1000.0}
    monkeypatch.setattr(dedup_mod.time, "monotonic", lambda: state["now"])
    d1 = TieredDedup()
    d1.submit(_event(device="A", code="X"))
    snap = d1.snapshot()
    # Simulate restart 10 minutes later — the port-tier entry should have aged out.
    snap["saved_at_wall"] = float(snap["saved_at_wall"]) - 10 * 60
    d2 = TieredDedup()
    d2.restore(snap)
    assert len(d2._port_seen) == 0


# ──────────────────────────── #4 auth required by default ───────────────────────


def test_assert_auth_raises_when_unconfigured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NETGRAPH_SPLUNK_HMAC_SECRET", raising=False)
    monkeypatch.delenv("NETGRAPH_INSECURE_DEV", raising=False)
    with pytest.raises(AuthMisconfigured):
        assert_auth_configured()


def test_assert_auth_accepts_explicit_dev_opt_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("NETGRAPH_SPLUNK_HMAC_SECRET", raising=False)
    monkeypatch.setenv("NETGRAPH_INSECURE_DEV", "1")
    assert assert_auth_configured() == "insecure_dev"


def test_assert_auth_accepts_hmac(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NETGRAPH_SPLUNK_HMAC_SECRET", "x")
    monkeypatch.delenv("NETGRAPH_INSECURE_DEV", raising=False)
    assert assert_auth_configured() == "hmac"


# ──────────────────────────── #6 hot/cold bus ───────────────────────────────────


def test_bus_routes_composite_to_hot() -> None:
    bus = EventBus(hot_capacity=4, cold_capacity=10)
    bus.publish({"event_id": "1", "composite": True, "code": "X"})
    bus.publish({"event_id": "2", "severity": "critical", "code": "Y"})
    bus.publish({"event_id": "3", "severity": "info", "code": "Z"})
    assert bus.stats.published_hot == 2
    assert bus.stats.published_cold == 1


def test_bus_cold_reservoir_holds_capacity() -> None:
    bus = EventBus(hot_capacity=2, cold_capacity=4)
    for i in range(100):
        bus.publish({"event_id": str(i), "severity": "info", "code": "Z"})
    assert len(bus._cold) == 4
    # Most cold publishes after the first 4 are reservoir-replaced or skipped;
    # the running count of replaced+skipped must equal published-after-fill.
    assert (
        bus.stats.reservoir_replaced_cold + bus.stats.reservoir_skipped_cold
        == 96
    )


def test_bus_tenant_filter() -> None:
    bus = EventBus()
    bus.publish({"event_id": "a", "code": "X"}, tenant_id="tenant-1")
    bus.publish({"event_id": "b", "code": "Y"}, tenant_id="tenant-2")
    assert len(bus.recent(tenant_id="tenant-1")) == 1
    assert len(bus.recent(tenant_id="tenant-2")) == 1
    assert len(bus.recent()) == 2


def test_bus_is_healthy_true_in_v2() -> None:
    assert EventBus().is_healthy() is True


# ──────────────────────────── #5 worker pool + #7 retry ─────────────────────────


@pytest.mark.asyncio
async def test_queue_retries_then_marks_failed() -> None:
    attempts: list[int] = []

    async def proc(payload: dict) -> None:
        attempts.append(payload.get("i", 0))
        raise RuntimeError("downstream broken")

    q = BoundedEventQueue(capacity=4, worker_count=1, max_retries=2,
                          retry_base_seconds=0.001)
    await q.start(proc)
    q.submit({"i": 1})
    await q.drain(timeout=2.0)
    await q.stop()
    assert q.stats.failed == 1
    assert q.stats.retries == 2
    assert len(attempts) == 3  # initial + 2 retries


# ──────────────────────────── #26 trace_id propagation ──────────────────────────


@pytest.mark.asyncio
async def test_e2e_request_returns_trace_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NETGRAPH_INSECURE_DEV", "1")
    monkeypatch.delenv("NETGRAPH_SPLUNK_HMAC_SECRET", raising=False)
    monkeypatch.setenv(
        "NETGRAPH_DEDUP_STATE_PATH",
        str(Path(tempfile.mkstemp(suffix="-dedup.json")[1])),
    )
    from httpx import ASGITransport, AsyncClient

    from src.splunk_adapter.main import app
    transport = ASGITransport(app=app)
    async with (
        AsyncClient(transport=transport, base_url="http://t") as client,
        app.router.lifespan_context(app),
    ):
        r = await client.post(
            "/splunk/alert",
            json={"host": "PAR-PE_VPN-01", "sourcetype": "cisco:iosxr:syslog",
                  "event": {"code": "BGP_NEIGHBOR_DOWN", "severity": "warning",
                            "facility": "ROUTING-BGP", "message": "x"}},
            headers={"X-Trace-Id": "abc123"},
        )
        assert r.status_code == 200
        assert r.json()["trace_id"] == "abc123"
