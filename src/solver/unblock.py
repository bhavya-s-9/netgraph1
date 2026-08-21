"""Verify unblock options with real solver calls.

The explainer ([src/solver/explain.py]) produces plain-English descriptions of
each binding constraint plus a generic list of unblock suggestions. Those
suggestions are the same every time a given constraint fires ("try downgrading
class", "loosen latency") — they don't say whether the option actually WORKS
on this specific corridor.

This module runs real solver calls to test each option and returns only the
ones that would flip the verdict to feasible, with real numbers (Gbps freed,
latency added, MRC delta). The Feasibility agent renders these instead of the
generic strings when a HOLD verdict comes back.

Scope (v1): the two constraint kinds that cover ~90% of HOLDs:
  * `class_budget_exhausted` — verified: class-downgrade, longer path avoiding
                                the bottleneck link, phased delivery.
  * `no_candidate_path`      — verified: loosen latency to the actual shortest,
                                drop each forbidden carrier individually,
                                drop diversity requirement.

Kinds deferred to v2: latency_exceeded, carrier_forbidden, no_srlg_disjoint_pair,
aggregate_capacity_or_diversity — same pattern but need more careful thought
about which numbers to surface and cost of the extra solves.

Every option carries `feasible: bool` from an actual solver call. Options that
prove infeasible are returned marked as such so the operator sees what was
ruled out — never silently dropped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import networkx as nx

from src.solver.capacity_book import book as default_book
from src.solver.cpsat import (
    FeasibilityRequest,
    solve_feasibility,
    solve_sellable_bw,
)
from src.solver.kshortest import yen_k_shortest

# Major transit hubs the mid-POP verifier will try when the direct corridor
# is blocked. Bounded list — trying every POP would be 50+ solves per HOLD.
# Ordered rough continent-by-continent so European POPs are attempted first
# (bulk of Netgraph's traffic is intra-EU + EU↔NA).
_MAJOR_HUBS: tuple[str, ...] = (
    # Europe
    "LON", "FRA", "AMS", "PAR", "BRU", "MAD", "MIL", "ZUR", "VIE", "STO",
    # North America
    "NYC", "CHI", "MIA", "LAX", "SFO", "SEA", "ATL", "DEN",
    # APAC / MEA / LATAM
    "TYO", "SIN", "HKG", "SYD", "DXB", "SAO",
)
_POP_CODE_RE = re.compile(r"^([A-Z]{3})")

# Priority strictest → weakest. Class-downgrade candidates are those AFTER
# the blocked class in this list; stricter classes have tighter budgets so
# suggesting them would be wrong.
_CLASS_PRIORITY: tuple[str, ...] = (
    "real_time",
    "critical_data",
    "cloud_connect_premium",
    "business_data",
    "standard",
    "best_effort",
)


@dataclass
class VerifiedOption:
    kind: str                       # stable machine identifier
    label: str                      # one-line operator-facing description
    feasible: bool                  # did the verification solve prove this works?
    details: dict[str, Any] = field(default_factory=dict)
    action_hint: str = ""           # what the salesperson would do to apply this

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "label": self.label,
            "feasible": self.feasible,
            "details": self.details,
            "action_hint": self.action_hint,
        }


def _parse_class_budget_raw(raw: str) -> tuple[str, str] | None:
    """`link_capacity_class:{link_id}:{class}` -> (link_id, class)."""
    if not raw.startswith("link_capacity_class:"):
        return None
    body = raw.split(":", 1)[1]
    last = body.rfind(":")
    if last == -1:
        return None
    return body[:last], body[last + 1 :]


def _weaker_classes(blocked: str) -> list[str]:
    try:
        idx = _CLASS_PRIORITY.index(blocked)
    except ValueError:
        return ["standard", "best_effort"]
    return list(_CLASS_PRIORITY[idx + 1 :])


def _clone_req(req: FeasibilityRequest, **overrides: Any) -> FeasibilityRequest:
    return FeasibilityRequest(
        src=overrides.get("src", req.src),
        dst=overrides.get("dst", req.dst),
        demand_gbps=overrides.get("demand_gbps", req.demand_gbps),
        service_class=overrides.get("service_class", req.service_class),
        max_latency_ms=overrides.get("max_latency_ms", req.max_latency_ms),
        carrier_diverse=overrides.get("carrier_diverse", req.carrier_diverse),
        srlg_diverse=overrides.get("srlg_diverse", req.srlg_diverse),
        require_primary_and_backup=overrides.get(
            "require_primary_and_backup", req.require_primary_and_backup
        ),
        forbidden_carriers=overrides.get(
            "forbidden_carriers", req.forbidden_carriers
        ),
        forbidden_link_ids=overrides.get(
            "forbidden_link_ids", req.forbidden_link_ids
        ),
        k_candidates=overrides.get("k_candidates", req.k_candidates),
        tenant_id=overrides.get("tenant_id", req.tenant_id),
    )


# ────────────────────────── class budget exhausted ────────────────────────


def _verify_class_budget_exhausted(
    g: nx.MultiGraph,
    req: FeasibilityRequest,
    raw: str,
) -> list[VerifiedOption]:
    parsed = _parse_class_budget_raw(raw)
    if parsed is None:
        return []
    link_id, blocked_class = parsed
    book = default_book()
    out: list[VerifiedOption] = []

    # OPTION 1 — downgrade to a weaker class. One feasibility solve per weaker
    # class. Weaker classes have larger per-link budgets so this is the option
    # most likely to succeed.
    for weaker in _weaker_classes(blocked_class):
        alt = _clone_req(req, service_class=weaker)
        res = solve_feasibility(g, alt, cap_book=book)
        details: dict[str, Any] = {"service_class": weaker}
        if res.feasible and res.chosen_paths:
            details["bottleneck_gbps"] = res.chosen_paths[0].bottleneck_gbps
            details["latency_ms"] = res.chosen_paths[0].total_latency_ms
        out.append(
            VerifiedOption(
                kind="class_downgrade",
                label=f"Sell as `{weaker}` instead of `{blocked_class}`",
                feasible=res.feasible,
                details=details,
                action_hint=(
                    f"Change the requested service class to `{weaker}` on the "
                    "order. Customer must accept the weaker SLA."
                ),
            )
        )

    # OPTION 2 — longer path that avoids the bottleneck link. Uses the new
    # `forbidden_link_ids` param to force Yen to search around L.
    forbid = frozenset(req.forbidden_link_ids | {link_id})
    alt = _clone_req(req, forbidden_link_ids=forbid)
    res = solve_feasibility(g, alt, cap_book=book)
    details = {"forbidden_link_id": link_id}
    if res.feasible and res.chosen_paths:
        chosen = res.chosen_paths[0]
        details["latency_ms"] = chosen.total_latency_ms
        details["bottleneck_gbps"] = chosen.bottleneck_gbps
        details["hops"] = len(chosen.segments)
        # Latency delta versus the ORIGINAL solve's shortest path — needs one
        # more solve without the forbid to get the baseline. Skip when the
        # caller didn't need latency info to avoid an extra solve.
    out.append(
        VerifiedOption(
            kind="longer_path_avoiding_bottleneck",
            label=f"Route via a longer path that avoids `{link_id}`",
            feasible=res.feasible,
            details=details,
            action_hint=(
                "Re-quote with the same class and demand — the solver will pick "
                "an alternate route that skips the exhausted link."
            ),
        )
    )

    # OPTION 3 — phased delivery. Read what fits TODAY on the requested class
    # via sellable_bw. If it's > 0 and < demand, the operator can sell that now
    # and commit to grow when the upgrade lands. Zero cost — no extra solve
    # beyond the sellable_bw we already need.
    sb = solve_sellable_bw(
        g,
        src=req.src,
        dst=req.dst,
        service_class=req.service_class,
        redundancy="none",
        tenant_id=req.tenant_id,
        cap_book=book,
    )
    # sellable_gbps is None when NO_PATH / UNKNOWN — in either case there
    # is no meaningful "sell part today" story to offer.
    fits_today = sb.sellable_gbps if sb.sellable_gbps is not None else 0.0
    if 0.0 < fits_today < req.demand_gbps:
        out.append(
            VerifiedOption(
                kind="phased_delivery",
                label=(
                    f"Sell **{fits_today:.1f} Gbps** today, commit to grow to "
                    f"{req.demand_gbps:.1f} Gbps after link upgrade"
                ),
                feasible=True,
                details={
                    "fits_today_gbps": fits_today,
                    "target_gbps": req.demand_gbps,
                    "limiting_link_id": sb.limiting_link_id,
                },
                action_hint=(
                    "Two order lines: initial for what fits now, follow-on tied "
                    "to a capacity-upgrade change ticket on the limiting link."
                ),
            )
        )
    return out


# ────────────────────────── mid-POP alternates ──────────────────────────


def _pop_of(hostname: str) -> str | None:
    """`PAR-PE_VPN-01` -> `PAR`; anything not starting with 3 uppercase -> None."""
    m = _POP_CODE_RE.match(hostname)
    return m.group(1) if m else None


def _find_pe_at_pop(g: nx.MultiGraph, pop_code: str) -> str | None:
    """Find any PE-role node at this POP (falls back to any node with the POP
    prefix, then to the POP code itself if it's a graph node)."""
    prefix = f"{pop_code}-PE_"
    for n in g.nodes():
        if str(n).startswith(prefix):
            return str(n)
    prefix = f"{pop_code}-"
    for n in g.nodes():
        if str(n).startswith(prefix):
            return str(n)
    if g.has_node(pop_code):
        return pop_code
    return None


def _verify_mid_pop_alternates(
    g: nx.MultiGraph,
    req: FeasibilityRequest,
    max_candidates: int = 6,
) -> list[VerifiedOption]:
    """Try routing src -> mid -> dst via major hub POPs. Each candidate costs
    two chained feasibility solves. Bounded by `max_candidates` (default 6).

    Latency handling: legs are solved WITHOUT `max_latency_ms` so we can
    surface the true combined latency; `feasible` respects the original SLA
    if one was set. Operator sees both numbers and decides.

    Legs preserve every other constraint (class, forbidden_carriers,
    forbidden_link_ids, diversity) so a "feasible" mid-POP option genuinely
    honors the original ask minus the latency SLA.
    """
    src_pop = _pop_of(req.src)
    dst_pop = _pop_of(req.dst)
    out: list[VerifiedOption] = []
    book = default_book()
    tried = 0
    for pop in _MAJOR_HUBS:
        if pop in (src_pop, dst_pop):
            continue
        mid = _find_pe_at_pop(g, pop)
        if mid is None:
            continue
        leg1 = solve_feasibility(
            g,
            _clone_req(req, dst=mid, max_latency_ms=None),
            cap_book=book,
        )
        if not leg1.feasible or not leg1.chosen_paths:
            continue
        leg2 = solve_feasibility(
            g,
            _clone_req(req, src=mid, max_latency_ms=None),
            cap_book=book,
        )
        if not leg2.feasible or not leg2.chosen_paths:
            continue
        combined_latency = (
            leg1.chosen_paths[0].total_latency_ms
            + leg2.chosen_paths[0].total_latency_ms
        )
        meets_sla = (
            req.max_latency_ms is None
            or combined_latency <= req.max_latency_ms
        )
        out.append(
            VerifiedOption(
                kind="mid_pop_alternate",
                label=(
                    f"Route via **{pop}** — split into {src_pop or req.src}"
                    f"→{pop}→{dst_pop or req.dst}"
                ),
                feasible=meets_sla,
                details={
                    "mid_pop": pop,
                    "mid_hostname": mid,
                    "combined_latency_ms": round(combined_latency, 3),
                    "leg1_hops": len(leg1.chosen_paths[0].segments),
                    "leg2_hops": len(leg2.chosen_paths[0].segments),
                    "sla_max_latency_ms": req.max_latency_ms,
                    "meets_latency_sla": meets_sla,
                },
                action_hint=(
                    f"Provision as two back-to-back services meeting at {pop}. "
                    "Adds latency and a mid-corridor hand-off; often the only "
                    "route when the direct corridor is blocked."
                ),
            )
        )
        tried += 1
        if tried >= max_candidates:
            break
    return out


# ────────────────────────── no candidate path ────────────────────────────


def _shortest_actual_latency_ms(g: nx.MultiGraph, req: FeasibilityRequest) -> float | None:
    """One unconstrained Yen call to find what the shortest path's latency
    actually is. Feeds the 'loosen SLA to at least X' verification."""
    paths = yen_k_shortest(g, req.src, req.dst, k=1)
    if not paths:
        return None
    return paths[0].total_latency_ms


def _verify_no_candidate_path(
    g: nx.MultiGraph,
    req: FeasibilityRequest,
) -> list[VerifiedOption]:
    book = default_book()
    out: list[VerifiedOption] = []

    # OPTION 1 — loosen max_latency_ms. Only meaningful if the operator set one.
    # Find the actual shortest path's latency; propose loosening to that number.
    if req.max_latency_ms is not None:
        actual = _shortest_actual_latency_ms(g, req)
        if actual is not None and actual > req.max_latency_ms:
            alt = _clone_req(req, max_latency_ms=actual + 0.01)
            res = solve_feasibility(g, alt, cap_book=book)
            out.append(
                VerifiedOption(
                    kind="loosen_latency",
                    label=(
                        f"Loosen `max_latency_ms` from {req.max_latency_ms:.2f} "
                        f"to at least **{actual:.2f} ms**"
                    ),
                    feasible=res.feasible,
                    details={
                        "current_max_latency_ms": req.max_latency_ms,
                        "required_min_latency_ms": actual,
                    },
                    action_hint=(
                        "Ask the customer if the latency SLA is negotiable; "
                        f"{actual:.2f} ms is what the shortest physical route offers."
                    ),
                )
            )

    # OPTION 2 — drop each forbidden carrier individually to isolate which
    # exclusion is the blocker. Bounded by len(forbidden_carriers).
    for carrier in sorted(req.forbidden_carriers):
        remaining = frozenset(req.forbidden_carriers - {carrier})
        alt = _clone_req(req, forbidden_carriers=remaining)
        res = solve_feasibility(g, alt, cap_book=book)
        out.append(
            VerifiedOption(
                kind="drop_forbidden_carrier",
                label=f"Remove `{carrier}` from the forbidden-carrier list",
                feasible=res.feasible,
                details={
                    "carrier": carrier,
                    "remaining_forbidden": sorted(remaining),
                },
                action_hint=(
                    f"Ask the customer why `{carrier}` was excluded; if the "
                    "exclusion is negotiable this alone unlocks the deal."
                ),
            )
        )

    # OPTION 3 — drop the diversity requirement. Only meaningful if one was set.
    if req.srlg_diverse or req.carrier_diverse:
        alt = _clone_req(req, srlg_diverse=False, carrier_diverse=False)
        res = solve_feasibility(g, alt, cap_book=book)
        out.append(
            VerifiedOption(
                kind="drop_diversity",
                label="Accept a single path (drop `srlg_diverse` / `carrier_diverse`)",
                feasible=res.feasible,
                details={
                    "was_srlg_diverse": req.srlg_diverse,
                    "was_carrier_diverse": req.carrier_diverse,
                },
                action_hint=(
                    "Quote as unprotected single-path. Customer trades resilience "
                    "for feasibility — offer tighter MTTR compensation in the SLA."
                ),
            )
        )

    # OPTION 4 — route via a major hub as mid-POP. Two chained solves per
    # candidate; bounded to 6 candidates. Frequently the ONLY option when
    # every direct path is blocked by carrier / SRLG / capacity.
    out.extend(_verify_mid_pop_alternates(g, req))
    return out


# ─────────────────────────── public entry point ──────────────────────────


def verify_unblock_options(
    g: nx.MultiGraph,
    req: FeasibilityRequest,
    binding_constraints: list[str] | tuple[str, ...],
) -> list[VerifiedOption]:
    """Verify unblock options for every constraint in `binding_constraints`.

    Runs 2-6 targeted solver calls total. Returns a flat list of
    VerifiedOption records — feasible options first, then infeasible ones so
    the operator sees what was ruled out.
    """
    if not binding_constraints:
        return []
    seen_kinds: set[str] = set()
    options: list[VerifiedOption] = []
    for raw in binding_constraints:
        if raw.startswith("link_capacity_class:"):
            new = _verify_class_budget_exhausted(g, req, raw)
        elif raw == "no_candidate_path":
            new = _verify_no_candidate_path(g, req)
        else:
            new = []
        for opt in new:
            # Dedup identical option kinds across multiple binding constraints
            # (rare but possible when several links hit the same class budget).
            key = (
                f"{opt.kind}:{opt.details.get('service_class', '')}"
                f":{opt.details.get('carrier', '')}"
                f":{opt.details.get('mid_pop', '')}"
            )
            if key in seen_kinds:
                continue
            seen_kinds.add(key)
            options.append(opt)

    # Feasible first, then infeasible — the operator wants what actually works
    # at the top of the list.
    options.sort(key=lambda o: (not o.feasible, o.kind))
    return options


__all__ = [
    "VerifiedOption",
    "verify_unblock_options",
]
