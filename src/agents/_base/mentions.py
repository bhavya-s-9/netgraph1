"""Mentions extractor — pull node/link/service refs out of tool results.

The chat UI wants to highlight the map alongside each turn. Every specialist
tool result carries the concrete IDs it touched (link_id, hostname, service_id,
customer_id, POP code). We walk the results, collect the IDs by kind, and
attach them to `AgentResponse` so the front-end can drive its topology panel
without re-parsing Markdown.

Design constraints:
  * No new tool calls — the IDs are already in the results the loop stored.
  * No LLM in the loop — pure Python traversal.
  * Silent on unknown shapes — we take what we recognise, skip the rest.
  * Capped output — the UI doesn't want 500 highlighted services.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable

_MAX_IDS_PER_KIND = 60


# POP codes are 3-letter uppercase (PAR, FRA, LON, HKG...). Hostnames start
# with a POP code prefix (PAR-P-01, PAR-PE_VPN-03). Both are cheap to spot.
_POP_RE = re.compile(r"^[A-Z]{3}$")
_HOSTNAME_POP_RE = re.compile(r"^([A-Z]{3})-")


@dataclass
class Mentions:
    pops: list[str] = field(default_factory=list)
    devices: list[str] = field(default_factory=list)
    link_ids: list[str] = field(default_factory=list)
    service_ids: list[str] = field(default_factory=list)
    customer_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "pops": self.pops,
            "devices": self.devices,
            "link_ids": self.link_ids,
            "service_ids": self.service_ids,
            "customer_ids": self.customer_ids,
        }

    def is_empty(self) -> bool:
        return not any([
            self.pops, self.devices, self.link_ids,
            self.service_ids, self.customer_ids,
        ])


def _add_pop(sink: set[str], v: Any) -> None:
    if not isinstance(v, str):
        return
    s = v.strip().upper()
    if _POP_RE.match(s):
        sink.add(s)


def _add_device(pop_sink: set[str], dev_sink: set[str], v: Any) -> None:
    if not isinstance(v, str):
        return
    dev_sink.add(v)
    m = _HOSTNAME_POP_RE.match(v.upper())
    if m:
        pop_sink.add(m.group(1))


def _walk(node: Any, out: dict[str, set[str]]) -> None:
    """Recursive walk — dicts by known keys, lists by element."""
    if isinstance(node, dict):
        # Direct-key extractors
        for k, v in node.items():
            if v is None:
                continue
            lk = k.lower()
            if lk in ("link_id", "limiting_link_id") and isinstance(v, str):
                out["link_ids"].add(v)
            elif lk == "link_ids" and isinstance(v, list):
                for x in v:
                    if isinstance(x, str):
                        out["link_ids"].add(x)
                    elif isinstance(x, list):
                        for xx in x:
                            if isinstance(xx, str):
                                out["link_ids"].add(xx)
            elif lk == "chosen_link_ids" and isinstance(v, list):
                for row in v:
                    if isinstance(row, list):
                        for x in row:
                            if isinstance(x, str):
                                out["link_ids"].add(x)
            elif lk in ("service_id",) and isinstance(v, str):
                out["service_ids"].add(v)
            elif lk in ("customer_id",) and isinstance(v, str):
                out["customer_ids"].add(v)
            elif lk in ("device", "hostname", "endpoint_a", "endpoint_b",
                        "src_resolved", "dst_resolved", "new_first_hop"):
                _add_device(out["pops"], out["devices"], v)
            elif lk in ("site", "pop", "endpoint_a_pop", "endpoint_b_pop",
                        "src", "dst", "headquarters_pop", "destination_pop"):
                _add_pop(out["pops"], v)
            elif lk == "nodes" and isinstance(v, list):
                for x in v:
                    _add_device(out["pops"], out["devices"], x)
            elif lk == "affected_devices" and isinstance(v, list):
                for x in v:
                    _add_device(out["pops"], out["devices"], x)
            # Recurse into anything nested
            if isinstance(v, (dict, list)):
                _walk(v, out)
    elif isinstance(node, list):
        for item in node:
            _walk(item, out)


def extract(tool_results: Iterable[dict[str, Any]]) -> Mentions:
    """Collect mentions across every tool result in the run."""
    sinks: dict[str, set[str]] = {
        "pops": set(),
        "devices": set(),
        "link_ids": set(),
        "service_ids": set(),
        "customer_ids": set(),
    }
    for result in tool_results:
        if not isinstance(result, dict):
            continue
        _walk(result, sinks)
    return Mentions(
        pops=sorted(sinks["pops"])[:_MAX_IDS_PER_KIND],
        devices=sorted(sinks["devices"])[:_MAX_IDS_PER_KIND],
        link_ids=sorted(sinks["link_ids"])[:_MAX_IDS_PER_KIND],
        service_ids=sorted(sinks["service_ids"])[:_MAX_IDS_PER_KIND],
        customer_ids=sorted(sinks["customer_ids"])[:_MAX_IDS_PER_KIND],
    )


__all__ = ["Mentions", "extract"]
