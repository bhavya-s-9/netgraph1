"""Translate raw solver binding-constraint strings into operator-facing explanations.

Solver strings like `link_capacity_class:BOM-CE-03--BOM-PE_VPN-01--aggregation--02569:standard`
are audit-grade identifiers, not answers a salesperson can read. This module
parses them and produces a structured dict the Feasibility agent can render
as plain-English "what's wrong / where / why / what can unblock this."

Recognised constraint kinds (six shapes the solver actually emits):
  * `link_capacity_class:{link_id}:{class}` — per-class budget exhausted.
  * `no_candidate_path`                     — solver found zero routes at all.
  * `aggregate_capacity_or_diversity`       — CP-SAT infeasible catch-all
                                               (usually class budget across
                                               multiple links + diversity).
  * `latency_ms_exceeded:{actual}>{limit}`  — reserved; not emitted today.
  * `srlg_disjoint_pair_not_found`          — reserved; not emitted today.
  * `carrier_forbidden:{carrier}`           — reserved; not emitted today.

Anything unrecognised gets a generic fallback with the raw string preserved
so nothing is hidden from an operator who wants to see the machine version.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ConstraintExplanation:
    kind: str                           # machine kind (stable identifier)
    headline: str                       # one-line "what's wrong"
    where: str                          # location / device / link in plain English
    why: str                            # paragraph explaining WHY this blocks the sale
    unblock_options: list[str] = field(default_factory=list)
    raw: str = ""                       # original solver string, kept for audit
    severity: str = "hold"              # "hold" (fixable) | "refuse" (contractual/legal)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "headline": self.headline,
            "where": self.where,
            "why": self.why,
            "unblock_options": self.unblock_options,
            "raw": self.raw,
            "severity": self.severity,
        }


# ─────────────────── device / link ID → plain English ───────────────────


_DEVICE_POP_RE = re.compile(r"^([A-Z]{3})-([A-Z_]+)-\d+")

# POP code → city (subset — the explainer needs friendly names, not all 57).
_POP_CITY: dict[str, str] = {
    "PAR": "Paris", "LON": "London", "FRA": "Frankfurt", "AMS": "Amsterdam",
    "MAD": "Madrid", "MIL": "Milan", "MUN": "Munich", "BRU": "Brussels",
    "LIS": "Lisbon", "ZUR": "Zurich", "DUB": "Dublin", "MAN": "Manchester",
    "LYS": "Lyon", "MAR": "Marseille", "STO": "Stockholm", "CPH": "Copenhagen",
    "HEL": "Helsinki", "WAW": "Warsaw", "PRG": "Prague", "VIE": "Vienna",
    "ATH": "Athens", "IST": "Istanbul",
    "NYC": "New York", "CHI": "Chicago", "MIA": "Miami", "LAX": "Los Angeles",
    "SFO": "San Francisco", "SEA": "Seattle", "DEN": "Denver", "ATL": "Atlanta",
    "YYZ": "Toronto", "YUL": "Montreal", "SAO": "São Paulo", "RIO": "Rio de Janeiro",
    "MEX": "Mexico City", "BOG": "Bogotá", "EZE": "Buenos Aires",
    "TYO": "Tokyo", "HKG": "Hong Kong", "SIN": "Singapore", "SYD": "Sydney",
    "BLR": "Bangalore", "BOM": "Mumbai", "DEL": "Delhi", "BKK": "Bangkok",
    "KUL": "Kuala Lumpur", "JKT": "Jakarta", "MNL": "Manila", "ICN": "Seoul",
    "PVG": "Shanghai", "CAI": "Cairo", "JNB": "Johannesburg", "DUR": "Durban",
    "LOS": "Lagos", "NBO": "Nairobi", "CMN": "Casablanca", "RUH": "Riyadh",
    "DOH": "Doha", "TLV": "Tel Aviv",
}

# Device role → plain English (from src/sim/topology/roles.py):
_ROLE_PLAIN: dict[str, str] = {
    "P": "backbone P router",
    "PE_VPN": "customer-facing PE router (L3VPN)",
    "PE_INTERNET": "customer-facing PE router (internet)",
    "CE": "customer-edge device",
    "BRANCH_CE": "branch-office customer edge",
    "RR": "route reflector",
    "ASBR": "AS boundary router",
    "OPTICAL_ROADM": "optical DWDM node",
    "TWAMP_PROBE": "TWAMP measurement probe",
    "DDOS_SCRUB": "DDoS scrubbing centre",
    "FW_VNF": "managed firewall",
    "SDWAN_HUB": "SD-WAN hub",
    "LEAF": "DC leaf switch",
    "SPINE": "DC spine switch",
    "AGG_SW": "aggregation switch",
    "MGMT_SW": "management switch",
}

_LINK_TYPE_PLAIN: dict[str, str] = {
    "metro": "metro aggregation",
    "backbone": "backbone",
    "backbone_ip": "IP backbone",
    "subsea_backbone": "subsea backbone",
    "backbone_terrestrial": "terrestrial backbone",
    "local_loop": "last-mile local loop",
    "aggregation": "customer-edge aggregation",
    "ibgp_rr": "iBGP overlay",
    "optical": "optical DWDM",
    "twamp_probe": "TWAMP measurement",
    "fw_attach": "firewall attachment",
    "sdwan_overlay": "SD-WAN overlay",
    "dcfabric": "DC fabric",
}

_CLASS_PLAIN: dict[str, str] = {
    "real_time": "Real-Time (voice/critical control-plane)",
    "critical_data": "Critical Data (transactions/financial)",
    "standard": "Standard (general business)",
    "best_effort": "Best Effort (bulk/backup)",
}


def _describe_device(hostname: str) -> str:
    """`BOM-CE-03` → `Mumbai customer-edge device (BOM-CE-03)`."""
    m = _DEVICE_POP_RE.match(hostname)
    if not m:
        return hostname
    pop, role = m.group(1), m.group(2)
    city = _POP_CITY.get(pop, pop)
    role_plain = _ROLE_PLAIN.get(role, role.lower().replace("_", " "))
    return f"{city} {role_plain} (`{hostname}`)"


def _describe_link(link_id: str) -> tuple[str, str, str]:
    """`BOM-CE-03--BOM-PE_VPN-01--aggregation--02569` →
    (short_desc, pop_where, layer_where).

    Real link_ids: `{host_a}--{host_b}--{link_type}--{seq}`.
    Falls back gracefully on unparseable strings.
    """
    parts = link_id.split("--")
    if len(parts) < 3:
        return (link_id, "", "")
    host_a, host_b, link_type = parts[0], parts[1], parts[2]
    a_pop_m = _DEVICE_POP_RE.match(host_a)
    b_pop_m = _DEVICE_POP_RE.match(host_b)
    a_pop = a_pop_m.group(1) if a_pop_m else ""
    b_pop = b_pop_m.group(1) if b_pop_m else ""
    layer_plain = _LINK_TYPE_PLAIN.get(link_type, link_type)
    if a_pop and b_pop and a_pop != b_pop:
        pop_where = f"{_POP_CITY.get(a_pop, a_pop)} ↔ {_POP_CITY.get(b_pop, b_pop)}"
    elif a_pop:
        pop_where = f"{_POP_CITY.get(a_pop, a_pop)} POP"
    else:
        pop_where = ""
    short = f"`{host_a} ↔ {host_b}` ({layer_plain})"
    return (short, pop_where, layer_plain)


def _describe_class(cls: str) -> str:
    return _CLASS_PLAIN.get(cls, cls.replace("_", " "))


# Priority order from strictest SLA (top) to weakest (bottom). When a
# class-budget is exhausted, we suggest classes BELOW the blocked one in
# this stack (weaker SLA = more headroom, cheaper to sell).
_CLASS_PRIORITY: tuple[str, ...] = (
    "real_time", "critical_data", "standard", "best_effort",
)


def _class_unblock_options(blocked_cls: str, layer_plain: str) -> list[str]:
    """Tailored unblock list for a class-budget-exhausted verdict.

    Key insight: if `critical_data` is full, suggesting `real_time` (a
    STRICTER class) is wrong — real_time has the tightest budget and is
    the LEAST likely to have headroom. Suggest classes with weaker SLA
    that get more of the link's raw capacity.
    """
    try:
        idx = _CLASS_PRIORITY.index(blocked_cls)
        weaker = list(_CLASS_PRIORITY[idx + 1:])
    except ValueError:
        weaker = ["standard", "best_effort"]

    options: list[str] = []
    if weaker:
        weaker_str = " or ".join(f"`{c}`" for c in weaker)
        options.append(
            f"Downgrade to a weaker service class ({weaker_str}) — the "
            f"budget for those is typically larger than `{blocked_cls}`. "
            "Customer must accept the looser SLA."
        )
    else:
        # blocked_cls is `best_effort` — no weaker class to fall back to.
        options.append(
            "Only `best_effort` traffic is left on this link — no weaker "
            "class to fall back to. This is a hard capacity ask."
        )
    options.extend([
        "Split the demand into two smaller services routed via different paths "
        "(the solver may find that neither smaller piece hits the same bottleneck)",
        f"Raise a capacity-upgrade ticket for the {layer_plain} link "
        "(transport engineering — 4–12 week lead time depending on carrier)",
        "Offer phased delivery — sell what fits now (e.g. 10G), commit to "
        "grow to the requested demand when the upgrade lands",
        f"If the customer can accept a longer path, ask the solver to avoid "
        f"the bottleneck link and re-run feasibility",
    ])
    return options


# ────────────────── per-constraint explainers ──────────────────


def _explain_link_capacity_class(raw: str, service_class_hint: str | None) -> ConstraintExplanation:
    """`link_capacity_class:{link_id}:{class}` — class budget on one link is out."""
    # Strip the leading kind, then split from the RIGHT once (link_id contains `:` and `--`).
    body = raw.split(":", 1)[1] if ":" in raw else raw
    # Find the last `:` to split off the class suffix.
    last_colon = body.rfind(":")
    if last_colon == -1:
        return _explain_unknown(raw)
    link_id = body[:last_colon]
    cls = body[last_colon + 1:] or service_class_hint or "standard"
    short, pop_where, layer_plain = _describe_link(link_id)
    class_plain = _describe_class(cls)
    where = f"{pop_where}, {layer_plain} layer" if pop_where else layer_plain
    return ConstraintExplanation(
        kind="class_budget_exhausted",
        headline=f"{class_plain} capacity budget is exhausted on {short}",
        where=where or "unknown layer",
        why=(
            f"This link's per-class budget for **{class_plain}** traffic is full. "
            "The path can carry the raw physical bandwidth, but each service class "
            "has its own budget (a fair-share ceiling) so no one class can starve the "
            "others. Right now this class has zero headroom left on this link."
        ),
        unblock_options=_class_unblock_options(cls, layer_plain),
        raw=raw,
        severity="hold",
    )


def _explain_no_candidate_path(raw: str) -> ConstraintExplanation:
    return ConstraintExplanation(
        kind="no_candidate_path",
        headline="No physical route exists between these two POPs under the current constraints",
        where="entire corridor",
        why=(
            "The solver couldn't find any path that satisfies the requested "
            "latency / capacity / carrier / SRLG constraints — most likely the "
            "constraints are collectively too tight for what the network offers "
            "on this corridor. Loosening one constraint (usually latency ceiling "
            "or forbidden-carrier list) often unlocks a viable route."
        ),
        unblock_options=[
            "Loosen the max_latency_ms bound (the customer's SLA may be tighter than needed)",
            "Drop one forbidden carrier from the exclusion list",
            "Drop `srlg_diverse` / `carrier_diverse` if you don't strictly need 1+1 protection",
            "Consider routing via an intermediate POP (add a mid-way corridor)",
            "Verify both endpoint POP codes are spelled correctly (the tool asks if unsure)",
        ],
        raw=raw,
        severity="hold",
    )


def _explain_aggregate(raw: str) -> ConstraintExplanation:
    return ConstraintExplanation(
        kind="aggregate_capacity_or_diversity",
        headline="Combined class-capacity + diversity constraints together make the request infeasible",
        where="across multiple links on the candidate paths",
        why=(
            "Each individual link has some headroom, but the combination of the "
            "requested class-budget across every link on the chosen path(s) "
            "AND the requested diversity guarantee (SRLG-disjoint / carrier-"
            "diverse / primary+backup) can't be satisfied simultaneously. "
            "Either the class budget or the diversity requirement is the pinch."
        ),
        unblock_options=[
            "Drop the diversity requirement if the customer can accept a single path",
            "Offer a stricter service class with more per-class headroom",
            "Split the demand across smaller services",
            "Raise capacity on the bottleneck links (transport engineering)",
        ],
        raw=raw,
        severity="hold",
    )


def _explain_latency_exceeded(raw: str) -> ConstraintExplanation:
    m = re.match(r"latency_ms_exceeded:([\d.]+)>([\d.]+)", raw)
    actual, limit = (m.group(1), m.group(2)) if m else ("?", "?")
    return ConstraintExplanation(
        kind="latency_exceeded",
        headline=f"Shortest available path is {actual} ms — the requested SLA cap is {limit} ms",
        where="corridor round-trip",
        why=(
            "Every candidate path between these two POPs has a p95 latency higher "
            "than the SLA cap the request set. This is a physical-distance problem "
            "(great-circle + fibre meander + queuing) more often than a topology "
            "problem — a lower cap usually needs a shorter physical route."
        ),
        unblock_options=[
            f"Loosen `max_latency_ms` to at least {actual} ms",
            "Route via a different intermediate POP that shortens the great-circle",
            "Offer a stricter service class with lower queuing latency",
            "If SLA is customer-contractual, escalate to network planning for a new short-path link",
        ],
        raw=raw,
        severity="hold",
    )


def _explain_srlg_disjoint(raw: str) -> ConstraintExplanation:
    return ConstraintExplanation(
        kind="no_srlg_disjoint_pair",
        headline="No SRLG-disjoint primary + backup pair exists on this corridor",
        where="corridor topology",
        why=(
            "Every candidate primary/backup pair shares at least one Shared-Risk "
            "Link Group — meaning one physical failure (same subsea cable, same "
            "duct, same carrier outage) would take BOTH paths down. The customer "
            "asked for 1+1 protection; the network can't deliver it on this corridor."
        ),
        unblock_options=[
            "Drop `srlg_diverse=true` if the customer accepts partial protection",
            "Offer a longer backup routed via a different geographic region",
            "Escalate to planning — a new geographically-diverse cable is a capex ask",
            "Sell as single-path with tighter MTTR compensation via SLA terms",
        ],
        raw=raw,
        severity="hold",
    )


def _explain_carrier_forbidden(raw: str) -> ConstraintExplanation:
    m = re.match(r"carrier_forbidden:(.+)", raw)
    carrier = m.group(1) if m else "unknown"
    return ConstraintExplanation(
        kind="carrier_forbidden",
        headline=f"Every candidate path uses `{carrier}`, which the customer forbade",
        where="corridor carrier attribution",
        why=(
            f"The operator excluded `{carrier}` from acceptable path carriers, "
            f"but every viable route on this corridor uses at least one segment "
            f"on `{carrier}`'s fibre. Removing this carrier from the exclusion "
            "list would unlock the deal — but the reason for the exclusion "
            "(competitive, regulatory, past-outage-blame) is usually non-negotiable."
        ),
        unblock_options=[
            f"Ask the customer if the `{carrier}` exclusion is hard or negotiable",
            f"Offer a longer geographically-different route that avoids `{carrier}`",
            "Escalate to network planning — a new IRU on this corridor with a different carrier",
        ],
        raw=raw,
        severity="hold",
    )


def _explain_unknown(raw: str) -> ConstraintExplanation:
    return ConstraintExplanation(
        kind="unknown_constraint",
        headline=f"Solver reported a constraint the explainer doesn't recognise",
        where="solver internals",
        why=(
            f"The solver returned `{raw}` — this is a valid audit-log identifier "
            "but the operator-facing explainer hasn't been taught to translate it. "
            "The verdict itself is still correct; you may want to look up the "
            "constraint in the solver docs or ping engineering."
        ),
        unblock_options=[
            "Escalate to engineering with the raw constraint string above",
        ],
        raw=raw,
        severity="hold",
    )


# ────────────────── public entry point ──────────────────


def explain_constraint(
    raw: str,
    service_class_hint: str | None = None,
) -> ConstraintExplanation:
    """Parse one binding-constraint string and return a structured explanation."""
    if not raw:
        return _explain_unknown(raw)
    if raw.startswith("link_capacity_class:"):
        return _explain_link_capacity_class(raw, service_class_hint)
    if raw == "no_candidate_path":
        return _explain_no_candidate_path(raw)
    if raw == "aggregate_capacity_or_diversity":
        return _explain_aggregate(raw)
    if raw.startswith("latency_ms_exceeded:"):
        return _explain_latency_exceeded(raw)
    if raw == "srlg_disjoint_pair_not_found":
        return _explain_srlg_disjoint(raw)
    if raw.startswith("carrier_forbidden:"):
        return _explain_carrier_forbidden(raw)
    return _explain_unknown(raw)


def explain_all(
    raw_list: list[str] | tuple[str, ...],
    service_class_hint: str | None = None,
) -> list[ConstraintExplanation]:
    """Explain every constraint in the list. Empty input returns []."""
    return [explain_constraint(r, service_class_hint) for r in (raw_list or [])]


__all__ = [
    "ConstraintExplanation",
    "explain_all",
    "explain_constraint",
]
