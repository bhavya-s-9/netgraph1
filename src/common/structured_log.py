"""Lightweight structured logger (audit gap #27).

Wraps loguru with a small adapter that always includes trace_id (if set via
`src.common.tracing`) plus arbitrary kv pairs. We intentionally avoid a hard
dependency on stdlib `logging` formatters or OTel here — loguru is already
in `pyproject.toml` and adequate for v2.

Usage:

    log_drop("dedup_port", device="PAR-PE_VPN-01", code="INTERFACE_DOWN")
    log_event("normalised", event_id="...", code="BGP_NEIGHBOR_DOWN")
    log_error("normalisation_failed", sourcetype="fictional")
"""

from __future__ import annotations

import sys
from typing import Any

from loguru import logger

from src.common import tracing

_INITIALISED = False


def _ensure_init() -> None:
    global _INITIALISED
    if _INITIALISED:
        return
    _INITIALISED = True
    logger.remove()
    logger.add(
        sys.stderr,
        level="INFO",
        serialize=True,  # JSON output suitable for log shippers
        backtrace=False,
        diagnose=False,
    )


def _enriched(kv: dict[str, Any]) -> dict[str, Any]:
    trace_id = tracing.get()
    if trace_id is not None:
        kv = {tracing.TRACE_ID_FIELD: trace_id, **kv}
    return kv


def log_event(event: str, **kv: Any) -> None:
    _ensure_init()
    logger.bind(**_enriched(kv)).info(event)


def log_drop(reason: str, **kv: Any) -> None:
    _ensure_init()
    logger.bind(reason=reason, **_enriched(kv)).info("dropped")


def log_error(event: str, **kv: Any) -> None:
    _ensure_init()
    logger.bind(**_enriched(kv)).warning(event)
