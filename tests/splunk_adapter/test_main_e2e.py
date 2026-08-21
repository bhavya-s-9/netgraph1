"""End-to-end pipeline: HTTP POST → queue → router → dedup → bus."""

from __future__ import annotations

import asyncio
import time

import pytest
from httpx import ASGITransport, AsyncClient

from src.sim.splunk_emitter import all_templates, render
from src.splunk_adapter.main import app, runtime
from src.twin.store.events import bus

_PARAMS = {
    "neighbor_ip": "10.0.0.1",
    "vrf": "default",
    "previous_state": "Established",
    "new_state": "Idle",
    "duration_established_seconds": 3600,
    "neighbor_id": "R42",
    "interface": "GigabitEthernet0/0/1",
    "process_id": 1,
    "flap_count": 5,
    "window_seconds": 60,
    "bundle_id": "Bundle-Ether1",
    "rx_power_dbm": -25.0,
    "threshold_dbm": -20.0,
    "temp_c": 78,
    "lsp_name": "PAR-LON-001",
    "backup_id": "B1",
    "policy_name": "POL-EF-001",
    "prefix": "10.10.0.0/24",
    "hostname": "PAR-PE_VPN-01",
    "uptime_seconds": 7200,
    "cpu_pct": 92,
    "threshold_pct": 80,
    "memory_pct": 88,
    "psu_id": "PSU-1",
    "fan_id": "FAN-2",
    "license_id": "LIC-CORE",
    "days_until_expiry": 14,
    "tunnel_id": "T-001",
    "site_a": "PAR-SITE-A",
    "site_b": "LON-SITE-B",
    "app_name": "office365",
    "service_id": "SVC-12345",
    "latency_ms": 120,
    "threshold_ms": 50,
    "loss_pct": 4,
    "jitter_ms": 30,
    "current_pct": 99.97,
    "minutes_to_breach": 45,
    "site_count": 3,
    "path_id": "P-XYZ",
    "carrier_id": "telia",
    "customer_id": "C-001",
    "minutes": 12,
}


async def _drain_pipeline() -> None:
    """Wait for the worker to clear the queue."""
    deadline = time.monotonic() + 2.0
    while runtime.queue.qsize() > 0:
        if time.monotonic() > deadline:
            return
        await asyncio.sleep(0.01)
    # The processor runs cooperatively; give it one more loop turn.
    await asyncio.sleep(0.01)


@pytest.fixture(autouse=True)
def _ensure_auth_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NETGRAPH_SPLUNK_HMAC_SECRET", raising=False)
    monkeypatch.setenv("NETGRAPH_INSECURE_DEV", "1")
    monkeypatch.setenv(
        "NETGRAPH_DEDUP_STATE_PATH",
        str(__import__("tempfile").mkstemp(suffix="-dedup.json")[1]),
    )


@pytest.mark.asyncio
async def test_post_alert_publishes_to_bus() -> None:
    tmpl = next(t for t in all_templates() if t.id == "BGP_NEIGHBOR_DOWN")
    payload = render(tmpl, "PAR-PE_VPN-01", _PARAMS).to_hec()

    transport = ASGITransport(app=app)
    # Use the lifespan manually because ASGITransport doesn't trigger it.
    async with (
        AsyncClient(transport=transport, base_url="http://t") as client,
        app.router.lifespan_context(app),
    ):
            bus().reset()
            runtime.dedup.reset()
            r = await client.post("/splunk/alert", json=payload)
            assert r.status_code == 200
            assert r.json()["accepted"] is True
            await _drain_pipeline()
            recent = bus().recent()
            assert len(recent) == 1
            assert recent[0]["device"] == "PAR-PE_VPN-01"
            assert recent[0]["code"] == "ADJCHANGE_DETAIL"
            assert recent[0]["category"] == "routing"


@pytest.mark.asyncio
async def test_dedup_collapses_burst() -> None:
    tmpl = next(t for t in all_templates() if t.id == "INTERFACE_DOWN")
    payload = render(tmpl, "PAR-PE_VPN-01", _PARAMS).to_hec()

    transport = ASGITransport(app=app)
    async with (
        AsyncClient(transport=transport, base_url="http://t") as client,
        app.router.lifespan_context(app),
    ):
            bus().reset()
            runtime.dedup.reset()
            for _ in range(5):
                await client.post("/splunk/alert", json=payload)
            await _drain_pipeline()
            assert bus().size() == 1
            assert runtime.dedup.stats.dropped_port == 4


@pytest.mark.asyncio
async def test_spike_no_event_loss_under_capacity() -> None:
    """50–100 ev/min spike must not lose events when queue capacity > burst."""
    tmpl = next(t for t in all_templates() if t.id == "CPU_THRESHOLD_EXCEEDED")
    transport = ASGITransport(app=app)
    async with (
        AsyncClient(transport=transport, base_url="http://t") as client,
        app.router.lifespan_context(app),
    ):
            bus().reset()
            runtime.dedup.reset()
            # 100 events, each from a distinct device → no dedup collapse.
            for i in range(100):
                payload = render(tmpl, f"PAR-P-{i:03d}", _PARAMS).to_hec()
                r = await client.post("/splunk/alert", json=payload)
                assert r.status_code == 200
                assert r.json()["accepted"] is True
            await _drain_pipeline()
            # Each device is a fresh (device, code) pair. Site-tier may collapse
            # them since they share (PAR, hardware) — that's correct NOC
            # behaviour. Just assert no overflow.
            assert runtime.queue.stats.overflow == 0


@pytest.mark.asyncio
async def test_unknown_sourcetype_counted_as_normalisation_error() -> None:
    transport = ASGITransport(app=app)
    async with (
        AsyncClient(transport=transport, base_url="http://t") as client,
        app.router.lifespan_context(app),
    ):
            bus().reset()
            runtime.normalisation_errors = 0
            r = await client.post(
                "/splunk/alert",
                json={"host": "x", "sourcetype": "fictional:format", "event": {}},
            )
            assert r.status_code == 200
            await _drain_pipeline()
            assert runtime.normalisation_errors == 1
            assert bus().size() == 0


@pytest.mark.asyncio
async def test_malformed_payload_rejected_at_http() -> None:
    transport = ASGITransport(app=app)
    async with (
        AsyncClient(transport=transport, base_url="http://t") as client,
        app.router.lifespan_context(app),
    ):
            r = await client.post("/splunk/alert", json={"sourcetype": "x"})
            assert r.status_code == 400


@pytest.mark.asyncio
async def test_stats_endpoint_shape() -> None:
    transport = ASGITransport(app=app)
    async with (
        AsyncClient(transport=transport, base_url="http://t") as client,
        app.router.lifespan_context(app),
    ):
            r = await client.get("/splunk/stats")
            assert r.status_code == 200
            stats = r.json()
            for key in ("queue", "dedup", "poller", "bus"):
                assert key in stats
            assert "high_watermark" in stats["queue"]
            assert "dropped_port" in stats["dedup"]


@pytest.mark.asyncio
async def test_sourcetypes_endpoint() -> None:
    transport = ASGITransport(app=app)
    async with (
        AsyncClient(transport=transport, base_url="http://t") as client,
        app.router.lifespan_context(app),
    ):
            r = await client.get("/splunk/sourcetypes")
            assert r.status_code == 200
            known = r.json()["known"]
            assert "splunk:itsi:notable" in known
            assert "phantom:action_result" in known
            assert "cisco:iosxr:syslog" in known
