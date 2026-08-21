"""trace_id propagation across the pipeline (audit gap #26).

Convention: the receiver mints a trace_id if the inbound request doesn't
carry one (`X-Trace-Id` header), then stitches it onto the event so that
downstream stages (queue → router → dedup → bus → agent) all log the same
correlation id. v3 will swap with OpenTelemetry's W3C trace-context.

Usage:

    trace_id = get_or_create(request.headers)
    with use(trace_id):
        ...  # any structured_log call inside this block emits trace_id

The contextvar is async-safe and survives across `await`.
"""

from __future__ import annotations

import contextvars
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

HEADER_TRACE_ID = "x-trace-id"
TRACE_ID_FIELD = "trace_id"

_TRACE_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "trace_id", default=None
)


def mint() -> str:
    return uuid.uuid4().hex


def get() -> str | None:
    return _TRACE_ID.get()


def get_or_create(headers: Mapping[str, str] | None = None) -> str:
    if headers is not None:
        lower = {k.lower(): v for k, v in headers.items()}
        incoming = lower.get(HEADER_TRACE_ID)
        if incoming:
            return incoming
    return mint()


@contextmanager
def use(trace_id: str) -> Iterator[str]:
    token = _TRACE_ID.set(trace_id)
    try:
        yield trace_id
    finally:
        _TRACE_ID.reset(token)
