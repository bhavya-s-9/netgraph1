"""Audit chain — hash-chained append-only event log.

Per `docs_netgraph/04-data_model.md` SQLite section + ADR-0011.
Single-writer guarantee enforced via `asyncio.Lock` inside this package.

Re-exports the most-used symbols so callers can import from the package
without picking a specific submodule.
"""

from __future__ import annotations

from src.agents.audit.chain import (
    GENESIS_HASH,
    AuditEvent,
    AuditRow,
    AuditWriter,
    compute_hash,
    get_writer,
)
from src.agents.audit.events import ALL_EVENT_TYPES

__all__ = [
    "ALL_EVENT_TYPES",
    "AuditEvent",
    "AuditRow",
    "AuditWriter",
    "GENESIS_HASH",
    "compute_hash",
    "get_writer",
]
