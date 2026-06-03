"""VendorModel — shared dataclass + helpers.

Per `docs_netgraph/01-vendor_specs.md` every vendor module instantiates one
`VendorModel`. Modules stay declarative: regex tables + small builder
callables. Engine + emitters consume the model via `get_vendor_model`.

Severity convention: RFC 5424 numeric (0=emergency .. 7=debug). PRI =
facility*8 + severity. Default facility = local7 (23).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from random import Random
from typing import Final

# RFC 3164 / 5424 facility codes (subset).
FACILITY_LOCAL7: Final[int] = 23
FACILITY_KERNEL: Final[int] = 0
FACILITY_USER: Final[int] = 1

SeverityName = str  # "emergency"..."debug"

SEVERITY_BY_NAME: Final[dict[str, int]] = {
    "emergency": 0, "alert": 1, "critical": 2, "error": 3,
    "warning": 4, "notice": 5, "info": 6, "debug": 7,
}


def pri(facility: int, severity_num: int) -> int:
    """RFC 5424 PRI = facility*8 + severity."""
    return facility * 8 + severity_num


@dataclass(frozen=True, slots=True)
class SyslogContext:
    """Inputs handed to a vendor syslog builder when formatting a wire line."""

    hostname: str
    ts_iso: str          # ISO-8601 timestamp ("2026-05-28T14:32:11Z")
    ts_bsd: str          # RFC 3164 "Mar  5 14:32:11"
    severity_num: int    # RFC 5424 numeric 0..7
    facility: int        # default local7
    process_name: str    # e.g. "rpd", "bgp", "kernel"
    process_pid: int     # 0 when not applicable
    sequence: int        # vendor-specific monotonic
    message: str         # rendered body (e.g. from fault template)


SyslogBuilder = Callable[[SyslogContext], str]


@dataclass(frozen=True, slots=True)
class VendorModel:
    """Static behavioural profile for one vendor."""

    vendor_id: str
    display_name: str
    os_versions: tuple[str, ...]
    os_version_weights: tuple[int, ...]   # parallel to os_versions

    syslog_builder: SyslogBuilder | None     # None for Ericsson (Prometheus path)
    syslog_parser: re.Pattern[str] | None    # None for Ericsson

    command_grammar: dict[str, re.Pattern[str]] = field(default_factory=dict)
    counter_names: tuple[str, ...] = ()
    snmp_oids: dict[str, str] = field(default_factory=dict)

    def pick_os_version(self, rng: Random) -> str:
        """Weighted choice from this vendor's OS pool."""
        return rng.choices(self.os_versions, weights=self.os_version_weights, k=1)[0]

    def parse_syslog(self, line: str) -> dict[str, str] | None:
        """Return named-group dict if parser matches; else None."""
        if self.syslog_parser is None:
            return None
        m = self.syslog_parser.match(line)
        return m.groupdict() if m else None

    def format_syslog(self, ctx: SyslogContext) -> str | None:
        """Render a wire-shape line; None when vendor uses non-syslog channel."""
        if self.syslog_builder is None:
            return None
        return self.syslog_builder(ctx)

    def has_command(self, intent_key: str) -> bool:
        return intent_key in self.command_grammar

    def match_command(self, line: str) -> tuple[str, dict[str, str]] | None:
        """Return (intent_key, capture_dict) for the first grammar rule that
        matches the line."""
        for key, pattern in self.command_grammar.items():
            m = pattern.match(line)
            if m:
                return key, m.groupdict()
        return None


__all__ = [
    "FACILITY_KERNEL",
    "FACILITY_LOCAL7",
    "FACILITY_USER",
    "SEVERITY_BY_NAME",
    "SeverityName",
    "SyslogBuilder",
    "SyslogContext",
    "VendorModel",
    "pri",
]
