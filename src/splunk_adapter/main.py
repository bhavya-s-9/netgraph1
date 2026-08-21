"""Splunk Adapter — port 8002.

Pipeline (per Phase 1 Round-5 acceptance + post-audit hardening):

    POST /splunk/alert
       │  HMAC verify         (audit #4: required by default)
       │  trace_id mint       (audit #26)
       ▼
    bounded asyncio.Queue with worker pool (audit #5)
       │  retry + backoff     (audit #7)
       ▼ worker
    sourcetype router (per-vendor + ITSI notable + SOAR)
       │  structured log on drop (audit #27)
       ▼
    tiered dedup with bounded LRU (audit #2)
       │  finer site key      (audit #9)
       │  broader clear detection (audit #3)
       │  persisted on shutdown   (audit #1)
       ▼
    Twin event bus (hot/cold split, audit #6)
"""

from __future__ import annotations

import contextlib
import json
import os
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request

from src.common import tracing
from src.common.structured_log import log_drop, log_error, log_event
from src.splunk_adapter.auth import AuthOutcome, assert_auth_configured
from src.splunk_adapter.auth import is_enabled as auth_enabled
from src.splunk_adapter.auth import verify as verify_signature
from src.splunk_adapter.dedup import TieredDedup
from src.splunk_adapter import history as event_history
from src.splunk_adapter.models import NormalisationError
from src.splunk_adapter.normalisers import known_sourcetypes, normalise
from src.splunk_adapter.poller import SavedSearchPoller, fetch_from_sim_http
from src.splunk_adapter.queue import BoundedEventQueue
from src.twin.store.events import bus as event_bus

POLLER_INTERVAL_SECONDS = 30.0
DEFAULT_TENANT_ID = "default"


def _dedup_state_path() -> Path:
    """Resolved at use-time so tests can monkeypatch the env var."""
    return Path(
        os.environ.get(
            "NETGRAPH_DEDUP_STATE_PATH",
            str(Path(__file__).resolve().parents[2] / "data" / "runtime" / "dedup_state.json"),
        )
    )


@dataclass
class AdapterRuntime:
    queue: BoundedEventQueue = field(default_factory=BoundedEventQueue)
    dedup: TieredDedup = field(default_factory=TieredDedup)
    poller: SavedSearchPoller | None = field(init=False, default=None)
    auth_mode: str = "uninitialised"
    normalisation_errors: int = 0
    dedup_drops_published_path: int = 0
    bus_publish_failures: int = 0
    dedup_state_loaded_entries: int = 0

    async def process(self, payload: dict[str, Any]) -> None:
        # trace_id either rides in via the payload (we stamped it at ingest)
        # or is freshly minted here.
        trace_id = str(payload.get("_trace_id") or tracing.mint())
        with tracing.use(trace_id):
            try:
                event = normalise(payload)
            except NormalisationError as err:
                self.normalisation_errors += 1
                log_drop(
                    "normalisation_failed",
                    sourcetype=payload.get("sourcetype"),
                    reason=str(err),
                )
                return
            tenant_id = str(payload.get("_tenant_id") or DEFAULT_TENANT_ID)
            verdict = self.dedup.submit(event, tenant_id=tenant_id)
            if verdict.duplicate:
                self.dedup_drops_published_path += 1
                log_drop(
                    f"dedup_{verdict.tier}",
                    device=event.device,
                    code=event.code,
                    site=event.site,
                    age_seconds=verdict.age_seconds,
                )
                return
            payload_out = event.model_dump(mode="json") | {"trace_id": trace_id}
            ok = event_bus().publish(payload_out, tenant_id=tenant_id)
            if not ok:
                self.bus_publish_failures += 1
                log_error("bus_publish_failed", code=event.code, device=event.device)
            else:
                # Cold-store append is best-effort — never raises into the
                # ingest path (see history.append docstring).
                event_history.append(payload_out | {"tenant_id": tenant_id})
                log_event(
                    "event_published",
                    code=event.code,
                    device=event.device,
                    category=event.category,
                )


runtime = AdapterRuntime()


def _save_dedup_state() -> None:
    path = _dedup_state_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(runtime.dedup.snapshot(), default=str), encoding="utf-8")
    except Exception:
        log_error("dedup_persist_failed", path=str(path))


def _load_dedup_state() -> None:
    path = _dedup_state_path()
    if not path.exists():
        return
    try:
        snap = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        log_error("dedup_load_failed", path=str(path))
        return
    runtime.dedup.restore(snap)
    runtime.dedup_state_loaded_entries = (
        len(snap.get("port", [])) + len(snap.get("device", [])) + len(snap.get("site", []))
    )


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Audit #4: fail fast if auth misconfigured (raises AuthMisconfigured).
    runtime.auth_mode = assert_auth_configured()
    log_event("adapter_starting", auth_mode=runtime.auth_mode)

    # asyncio primitives must be created inside the running loop.
    runtime.queue = BoundedEventQueue()
    _load_dedup_state()
    await runtime.queue.start(runtime.process)
    runtime.poller = SavedSearchPoller(
        submit=runtime.queue.submit,
        fetch=fetch_from_sim_http,
        interval_seconds=POLLER_INTERVAL_SECONDS,
    )
    await runtime.poller.start()
    try:
        yield
    finally:
        if runtime.poller is not None:
            await runtime.poller.stop()
        await runtime.queue.stop()
        _save_dedup_state()
        log_event("adapter_stopped")


app = FastAPI(title="Netgraph Splunk Adapter", version="0.4.0", lifespan=lifespan)


def _reject(reason: str, status: int = 401) -> HTTPException:
    return HTTPException(status_code=status, detail=reason)


async def _enforce_auth(request: Request) -> bytes:
    body = await request.body()
    outcome: AuthOutcome = verify_signature(dict(request.headers), body)
    if not outcome.ok:
        log_error(
            "webhook_auth_rejected",
            reason=outcome.reason,
            client=request.client.host if request.client else None,
        )
        raise _reject(outcome.reason or "unauthorised", status=401)
    return body


def _stamp_envelope(payload: dict[str, Any], trace_id: str, tenant_id: str) -> dict[str, Any]:
    return payload | {"_trace_id": trace_id, "_tenant_id": tenant_id}


@app.post("/splunk/alert")
async def receive_alert(request: Request) -> dict[str, Any]:
    """Receive one Splunk HEC-shaped event. Returns acceptance status."""
    await _enforce_auth(request)
    trace_id = tracing.get_or_create(dict(request.headers))
    tenant_id = request.headers.get("x-tenant-id") or DEFAULT_TENANT_ID
    with tracing.use(trace_id):
        payload = await request.json()
        if not isinstance(payload, dict):
            raise _reject("payload must be a JSON object", status=400)
        if "host" not in payload or "sourcetype" not in payload:
            raise _reject("payload missing host or sourcetype", status=400)
        stamped = _stamp_envelope(payload, trace_id, tenant_id)
        accepted = runtime.queue.submit(stamped)
        if not accepted:
            log_drop("queue_overflow", trace_id=trace_id)
        return {
            "accepted": accepted,
            "trace_id": trace_id,
            "queue_depth": runtime.queue.qsize(),
            "queue_overflow": runtime.queue.stats.overflow,
        }


@app.post("/splunk/alert/batch")
async def receive_batch(request: Request) -> dict[str, Any]:
    await _enforce_auth(request)
    trace_id = tracing.get_or_create(dict(request.headers))
    tenant_id = request.headers.get("x-tenant-id") or DEFAULT_TENANT_ID
    with tracing.use(trace_id):
        payload = await request.json()
        if not isinstance(payload, list):
            raise _reject("batch payload must be a JSON array", status=400)
        accepted = 0
        rejected = 0
        for ev in payload:
            valid = isinstance(ev, dict) and "host" in ev and "sourcetype" in ev
            if valid:
                stamped = _stamp_envelope(ev, trace_id, tenant_id)
                if runtime.queue.submit(stamped):
                    accepted += 1
                else:
                    rejected += 1
            else:
                rejected += 1
        return {
            "accepted": accepted,
            "rejected": rejected,
            "trace_id": trace_id,
            "queue_depth": runtime.queue.qsize(),
            "queue_overflow": runtime.queue.stats.overflow,
        }


@app.get("/splunk/recent")
def recent(limit: int = 50, tenant_id: str | None = None) -> list[dict[str, Any]]:
    """Recently published normalised events from the Twin bus."""
    return event_bus().recent(limit=limit, tenant_id=tenant_id)


@app.get("/splunk/history")
def history(
    since_hours: int = 24 * 30,
    link_id: str | None = None,
    device: str | None = None,
    site: str | None = None,
    code: str | None = None,
    severity: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """Cold-store event history search — repeat-offender / trend queries.

    Reads day-rotated JSONL files under `data/history/`. Every filter is
    optional; at least one is strongly recommended, otherwise the caller
    just gets the last `limit` events across all fields.
    """
    res = event_history.search(
        since_hours=since_hours,
        link_id=link_id,
        device=device,
        site=site,
        code=code,
        severity=severity,
        limit=limit,
    )
    return {
        "n_matches": res.n_matches,
        "scanned_files": res.scanned_files,
        "scanned_lines": res.scanned_lines,
        "since_hours": since_hours,
        "filters": {
            "link_id": link_id, "device": device, "site": site,
            "code": code, "severity": severity,
        },
        "oldest_match_at": res.oldest_match_at,
        "newest_match_at": res.newest_match_at,
        "matches": res.matches,
    }


@app.get("/splunk/sourcetypes")
def sourcetypes() -> dict[str, Any]:
    return {"known": list(known_sourcetypes())}


@app.get("/splunk/stats")
def stats() -> dict[str, Any]:
    qs = runtime.queue.stats
    ds = runtime.dedup.stats
    bus_stats = event_bus().stats
    return {
        "auth_mode": runtime.auth_mode,
        "auth_enabled": auth_enabled(),
        "queue": {
            "capacity": runtime.queue.capacity,
            "workers": runtime.queue.worker_count,
            "size": runtime.queue.qsize(),
            "enqueued": qs.enqueued,
            "processed": qs.processed,
            "overflow": qs.overflow,
            "failed": qs.failed,
            "retries": qs.retries,
            "high_watermark": qs.high_watermark,
        },
        "dedup": {
            "accepted": ds.accepted,
            "dropped_port": ds.dropped_port,
            "dropped_device": ds.dropped_device,
            "dropped_site": ds.dropped_site,
            "site_clears": ds.site_clears,
            "evictions_port": ds.evictions_port,
            "evictions_device": ds.evictions_device,
            "evictions_site": ds.evictions_site,
            "loaded_entries_on_start": runtime.dedup_state_loaded_entries,
        },
        "poller": (
            {
                "ticks": runtime.poller.stats.ticks,
                "events_polled": runtime.poller.stats.events_polled,
                "events_forwarded": runtime.poller.stats.events_forwarded,
                "events_seen_skipped": runtime.poller.stats.events_seen_skipped,
                "events_overflow": runtime.poller.stats.events_overflow,
                "fetch_failures": runtime.poller.stats.fetch_failures,
            }
            if runtime.poller is not None
            else None
        ),
        "normalisation_errors": runtime.normalisation_errors,
        "bus_publish_failures": runtime.bus_publish_failures,
        "bus": {
            "size": event_bus().size(),
            "hot_size": len(event_bus().hot(limit=1_000_000)),
            "published": bus_stats.published,
            "published_hot": bus_stats.published_hot,
            "published_cold": bus_stats.published_cold,
            "evicted_hot": bus_stats.evicted_hot,
            "reservoir_replaced_cold": bus_stats.reservoir_replaced_cold,
            "reservoir_skipped_cold": bus_stats.reservoir_skipped_cold,
            "is_healthy": event_bus().is_healthy(),
        },
    }


@app.post("/splunk/reset")
async def reset() -> dict[str, str]:
    """Drain in-flight + reset all counters. Test/dev only."""
    await runtime.queue.drain(timeout=2.0)
    runtime.dedup.reset()
    runtime.normalisation_errors = 0
    runtime.dedup_drops_published_path = 0
    runtime.bus_publish_failures = 0
    event_bus().reset()
    return {"status": "reset"}


@app.get("/health")
@app.get("/splunk/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "splunk_adapter"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("src.splunk_adapter.main:app", host="127.0.0.1", port=8002, reload=False)
