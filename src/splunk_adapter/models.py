"""Canonical Twin event shape produced by every normaliser.

A `TwinEvent` is the format the rest of Netgraph speaks. Vendor-specific
fields collapse into `attrs`; the top-level fields are the ones downstream
consumers (dedup, agents, store) actually read.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

Severity = Literal["debug", "info", "notice", "warning", "error", "critical"]

Category = Literal[
    "routing",
    "interface",
    "optical",
    "mpls",
    "sr_policy",
    "hardware",
    "system",
    "license",
    "sdwan",
    "sla",
    "correlation",
    "security",
    "unknown",
]

Source = Literal[
    "splunk_webhook",
    "splunk_poller",
    "itsi_notable",
    "soar_action",
]

_HOSTNAME_POP_RE = re.compile(r"^([A-Z]{3})-")


def derive_site(hostname: str) -> str | None:
    """Extract POP code (`PAR`, `LON`, ...) from a hostname like `PAR-PE_VPN-03`."""
    m = _HOSTNAME_POP_RE.match(hostname)
    return m.group(1) if m else None


class TwinEvent(BaseModel):
    """Canonical event shape consumed by Twin's event bus."""

    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    received_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    occurred_at: datetime

    source: Source
    sourcetype: str

    device: str
    site: str | None = None
    interface: str | None = None

    severity: Severity
    code: str
    category: Category
    message: str

    attrs: dict[str, Any] = Field(default_factory=dict)

    composite: bool = False
    underlying_event_ids: list[str] = Field(default_factory=list)


class NormalisationError(ValueError):
    """Raised when a payload can't be normalised — caller logs + skips."""
