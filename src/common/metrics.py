"""Per-process Prometheus metrics registry.

Each process creates its own registry via `make_registry(process_name)` so the
`/metrics` endpoint exposes only that process's counters. A few standard
metrics are pre-registered (request count + latency).
"""

from __future__ import annotations

from collections.abc import Callable

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)


class ProcessMetrics:
    """Container holding the standard per-process metrics."""

    def __init__(self, process_name: str, registry: CollectorRegistry) -> None:
        self.registry = registry
        self.process_name = process_name

        self.requests_total = Counter(
            "http_requests_total",
            "Total HTTP requests handled by this process.",
            labelnames=("process", "method", "path", "status"),
            registry=registry,
        )
        self.request_duration = Histogram(
            "http_request_duration_seconds",
            "HTTP request handling latency.",
            labelnames=("process", "method", "path"),
            registry=registry,
        )
        self.ws_clients = Counter(
            "websocket_clients_total",
            "WebSocket connections accepted.",
            labelnames=("process", "endpoint"),
            registry=registry,
        )

    def observe_request(self, method: str, path: str, status: int, duration_s: float) -> None:
        labels = (self.process_name, method, path)
        self.requests_total.labels(*labels, str(status)).inc()
        self.request_duration.labels(*labels).observe(duration_s)


def make_registry(process_name: str) -> tuple[CollectorRegistry, ProcessMetrics]:
    """Allocate a fresh Prometheus registry + standard metrics for a process."""
    registry = CollectorRegistry()
    metrics = ProcessMetrics(process_name, registry)
    return registry, metrics


def render_metrics(registry: CollectorRegistry) -> tuple[bytes, str]:
    """Return (body, content-type) for the `/metrics` endpoint."""
    return generate_latest(registry), CONTENT_TYPE_LATEST


def serve_metrics_handler(registry: CollectorRegistry) -> Callable[[], tuple[bytes, str]]:
    """Return a zero-arg callable suited for FastAPI route handlers."""

    def _handler() -> tuple[bytes, str]:
        return render_metrics(registry)

    return _handler


__all__ = [
    "ProcessMetrics",
    "make_registry",
    "render_metrics",
    "serve_metrics_handler",
]
