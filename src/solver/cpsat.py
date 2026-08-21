"""CP-SAT wrapper — feasibility + sellable bandwidth + redistribute-existing.

Round-5 Phase 2 acceptance:
  * Per-class capacity budgets in the constraint model
  * `carrier_diverse` + `srlg_diverse` as first-class constraints
  * Redistribute-existing delta solver as separate mode

CP-SAT model (feasibility):
  Candidate paths come from k-shortest-feasible. One binary `x_p` per path.
  exactly_one(x_p) over the path set if a path is required, else at most_one.
  For each link L touched by any candidate, sum of x_p × demand for paths
  using L must be ≤ remaining-headroom-for-(L, class).
  Diversity constraints: at_most_one(x_p) for paths sharing a forbidden
  carrier/SRLG when `carrier_diverse=True` or `srlg_diverse=True`.

CP-SAT integer-Gbps convention: demand × 10 (one decimal place precision).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

import networkx as nx
from ortools.sat.python import cp_model

from src.solver.capacity_book import CapacityBook
from src.solver.capacity_book import book as default_book
from src.solver.kshortest import (
    DEFAULT_WEIGHT,
    Path,
    k_shortest_feasible,
    latency_bounded_k_shortest,
)
from src.solver.proof import Proof
from src.solver.proof import new as new_proof
from src.solver.status import TraceStatus

CPSAT_TIME_LIMIT_SECONDS = 5.0
GBPS_SCALE = 10  # one-decimal precision


@dataclass
class FeasibilityRequest:
    src: str
    dst: str
    demand_gbps: float
    service_class: str
    max_latency_ms: float | None = None
    carrier_diverse: bool = False
    srlg_diverse: bool = False
    require_primary_and_backup: bool = False
    forbidden_carriers: frozenset[str] = field(default_factory=frozenset)
    forbidden_link_ids: frozenset[str] = field(default_factory=frozenset)
    k_candidates: int = 8
    tenant_id: str = "default"


@dataclass
class FeasibilityResult:
    feasible: bool
    chosen_paths: tuple[Path, ...]
    binding_constraints: tuple[str, ...]
    relaxation_suggestions: tuple[str, ...]
    proof: Proof


def _graph_without_links(
    g: nx.MultiGraph, forbidden_link_ids: frozenset[str]
) -> nx.MultiGraph:
    """Return a copy of `g` with every edge whose `link_id` attribute is in
    `forbidden_link_ids` removed.

    Used by the unblock verifier to answer "does an alternate path exist that
    avoids link L?" — must be a graph-level pre-filter, not a post-filter on
    Yen's top-k output. If the cheapest k paths all use L, filtering after Yen
    yields empty even when longer alternates exist; filtering the graph first
    forces Yen to find those alternates.
    """
    h: nx.MultiGraph = nx.MultiGraph()
    h.add_nodes_from(g.nodes(data=True))
    for u, v, key, attrs in g.edges(keys=True, data=True):
        if attrs.get("link_id") in forbidden_link_ids:
            continue
        h.add_edge(u, v, key=key, **attrs)
    return h


def _candidate_paths(g: nx.MultiGraph, req: FeasibilityRequest) -> list[Path]:
    """Generate path candidates honouring all of latency, capacity, AND
    forbidden-carrier constraints (audit #2 + #9).

    `forbidden_carriers` and `forbidden_link_ids` are applied as graph-level
    pre-filters — applying them after top-k would cause `candidates=[]`
    whenever the cheapest paths all use the excluded resource, even though
    alternatives exist further down Yen's enumeration.
    """
    if req.forbidden_link_ids:
        g = _graph_without_links(g, req.forbidden_link_ids)
    if req.max_latency_ms is not None:
        return latency_bounded_k_shortest(
            g, req.src, req.dst,
            k=req.k_candidates,
            max_latency_ms=req.max_latency_ms,
            min_capacity_gbps=req.demand_gbps,
            weight=DEFAULT_WEIGHT,
            forbidden_carriers=req.forbidden_carriers,
        )
    return k_shortest_feasible(
        g, req.src, req.dst,
        k=req.k_candidates,
        demand_gbps=req.demand_gbps,
        weight=DEFAULT_WEIGHT,
        forbidden_carriers=req.forbidden_carriers,
    )


def _scale(gbps: float) -> int:
    return int(round(gbps * GBPS_SCALE))


def _paths_share_carrier(p1: Path, p2: Path) -> bool:
    c1 = {s.carrier_id for s in p1.segments if s.carrier_id}
    c2 = {s.carrier_id for s in p2.segments if s.carrier_id}
    return not c1.isdisjoint(c2)


def _paths_share_srlg(p1: Path, p2: Path) -> bool:
    return not p1.srlg_union.isdisjoint(p2.srlg_union)


def _paths_share_any_link(p1: Path, p2: Path) -> bool:
    """Two paths share an edge if any segment's parallel_link_ids overlap.

    Used to auto-enforce edge-disjointness when a backup path is required.
    """
    def _link_set(p: Path) -> set[str]:
        out: set[str] = set()
        for s in p.segments:
            if s.parallel_link_ids:
                out.update(s.parallel_link_ids)
            elif s.link_id:
                out.add(s.link_id)
        return out

    return not _link_set(p1).isdisjoint(_link_set(p2))


def _path_link_ids(p: Path) -> tuple[str, ...]:
    return tuple(s.link_id for s in p.segments)


@dataclass(frozen=True, slots=True)
class LinkHeadrooms:
    """The two independent capacity constraints on a link, plus which one
    binds. Every solver call now enforces BOTH:

      * `class_head_gbps`   = reservation lens: class_budget − class_committed
                              (bounded by the 95 % all-tenants ceiling)
      * `oper_head_gbps`    = operational lens: 0.95 × physical − current_traffic
                              (from the deterministic traffic snapshot)

    `effective_head_gbps` is the minimum of the two — that's the actual
    Gbps a new demand can add on this link. `binding_reason` records
    which constraint won, so the proof can explain infeasibility precisely
    ("this link's real_time class budget is full" vs "this link is already
    carrying 92 Gbps of live traffic").
    """

    link_id: str
    physical_gbps: float
    current_traffic_gbps: float
    class_head_gbps: float
    oper_head_gbps: float
    effective_head_gbps: float
    binding_reason: str          # "class_budget" | "operational_ceiling" | "both" | "overloaded"
    traffic_status: str          # traffic snapshot status.value
    class_committed_gbps: float


def _link_headrooms(
    link_id: str,
    physical_gbps: float,
    service_class: str,
    cap_book: CapacityBook,
    tenant_id: str,
    traffic_snap: Any,           # LinkTraffic or None
) -> LinkHeadrooms:
    """Compute the (class, operational) headroom pair.

    Semantics for the traffic-snap argument:

      * `traffic_snap.status == OVERLOADED` → oper_head = 0, binding =
        "overloaded" (link is already carrying more than 95 %).
      * `traffic_snap.status in {COMPUTED, NO_TRAFFIC}` → normal case:
        `oper_head = 0.95×physical − current_traffic`.
      * `traffic_snap is None` OR `status == UNKNOWN` → operational lens
        is INERT for this link (no data → assume 0 current traffic → full
        95 % headroom). We DO NOT propagate whole-solve UNKNOWN from a
        single-link snapshot miss; that case is reserved for outright
        bootstrap failure at the top of the solve. Rationale: a caller
        may legitimately pass a custom graph whose links aren't in the
        global traffic snapshot (isolated tests, degradation scenarios).
        In production, all real-topology links ARE in the snapshot after
        bootstrap, so this branch is not reached for the default flow.
    """
    from src.solver.status import TraceStatus
    class_head = cap_book.remaining_for_class(
        link_id, service_class, tenant_id=tenant_id
    )
    if class_head is None:
        class_head = 0.0

    class_committed = cap_book.committed(link_id, service_class, tenant_id=tenant_id)
    ceiling = 0.95 * physical_gbps

    if traffic_snap is None or (
        hasattr(traffic_snap, "status")
        and traffic_snap.status == TraceStatus.UNKNOWN
    ):
        # Operational lens inert — no data for this link.
        current = 0.0
        oper_head = ceiling
        traffic_status = TraceStatus.UNKNOWN.value
        effective = min(class_head, oper_head)
        # Since oper_head == ceiling ≥ class_head (in every non-pathological
        # case), binding is class_budget when it differs.
        binding = "class_budget" if effective == class_head else "operational_ceiling"
    else:
        current = float(traffic_snap.current_traffic_gbps)
        traffic_status = traffic_snap.status.value
        if traffic_snap.status == TraceStatus.OVERLOADED:
            oper_head = 0.0
            binding = "overloaded"
            effective = 0.0
        else:
            oper_head = max(0.0, ceiling - current)
            effective = min(class_head, oper_head)
            if abs(class_head - oper_head) < 1e-6:
                binding = "both"
            elif effective == class_head:
                binding = "class_budget"
            else:
                binding = "operational_ceiling"

    return LinkHeadrooms(
        link_id=link_id,
        physical_gbps=physical_gbps,
        current_traffic_gbps=current,
        class_head_gbps=round(class_head, 6),
        oper_head_gbps=round(oper_head, 6),
        effective_head_gbps=round(effective, 6),
        binding_reason=binding,
        traffic_status=traffic_status,
        class_committed_gbps=round(class_committed, 6),
    )


def _stamp_solver_provenance(
    proof: Proof,
    *,
    view: Any | None = None,
    cap_book: CapacityBook | None = None,
) -> None:
    """Attach topology_hash, capacity_snapshot_hash, traffic_state_hash and
    active_faults to a Proof — the audit's provenance requirement.

    Safe to call even when the sim isn't running: any missing state
    (traffic not initialised, no active cuts) is left as its schema default
    (`None` / empty tuple), which is honest — it means we DIDN'T stamp
    that field, not that the state was empty.
    """
    from src.solver.graph import topology as topology_fn
    v = view or topology_fn()
    tp_hash = v.topology_hash

    cap_hash = cap_book.snapshot_hash() if cap_book is not None else None

    tr_hash: str | None = None
    try:
        from src.sim.traffic_state import traffic_state
        ts = traffic_state()
        if ts.is_initialized():
            tr_hash = ts.snapshot_hash()
    except Exception:
        tr_hash = None

    active_cuts: tuple[str, ...] = ()
    try:
        from src.sim.fault_injector import store as cut_store
        active_cuts = tuple(sorted(cut_store().cut_link_ids()))
    except Exception:
        active_cuts = ()

    proof.stamp_provenance(
        topology_hash=tp_hash,
        capacity_snapshot_hash=cap_hash,
        traffic_state_hash=tr_hash,
        active_faults=active_cuts,
    )


def solve_feasibility(  # noqa: PLR0912, PLR0915 — CP-SAT setup has inherently many branches
    g: nx.MultiGraph,
    req: FeasibilityRequest,
    cap_book: CapacityBook | None = None,
    *,
    topology_view: Any | None = None,
) -> FeasibilityResult:
    # Bootstrap ONLY when the caller relies on the default global book.
    # Callers who pass their own `cap_book` are managing state themselves
    # (unit tests, degradation scenarios, isolated snapshots) — we must
    # not bootstrap around them.
    #
    # If bootstrap fails, DO NOT continue into CP-SAT. Fail loud with an
    # UNKNOWN status result — that's what the whole zero-vs-unknown audit
    # exists to enforce. The old `try/except pass` reintroduced the exact
    # silent-degradation the audit set out to fix.
    from src.solver.bootstrap import BootstrapError, ensure_bootstrapped, is_bootstrapped

    inputs = {
        "src": req.src, "dst": req.dst, "demand_gbps": req.demand_gbps,
        "service_class": req.service_class,
        "max_latency_ms": req.max_latency_ms,
        "carrier_diverse": req.carrier_diverse,
        "srlg_diverse": req.srlg_diverse,
        "require_primary_and_backup": req.require_primary_and_backup,
    }
    using_default_book = cap_book is None
    if using_default_book:
        try:
            ensure_bootstrapped()
        except BootstrapError as bx:
            with new_proof("solve_feasibility", inputs) as proof:
                proof.add_explanation(
                    f"bootstrap failed — cannot compute feasibility: {bx}"
                )
                proof.result = {
                    "feasible": False,
                    "status": TraceStatus.UNKNOWN.value,
                    "bootstrap_error": str(bx),
                }
                return FeasibilityResult(
                    feasible=False,
                    chosen_paths=(),
                    binding_constraints=("state_unavailable",),
                    relaxation_suggestions=(
                        "retry after sim service is up",
                    ),
                    proof=proof,
                )

    cap_book = cap_book or default_book()
    with new_proof("solve_feasibility", inputs) as proof:
        _stamp_solver_provenance(proof, view=topology_view, cap_book=cap_book)
        # If using default book, note that traffic state should be
        # initialised (by ensure_bootstrapped above).
        if using_default_book and not is_bootstrapped():
            proof.add_explanation(
                "warning: default cap_book in use but is_bootstrapped()=False"
            )
        candidates = _candidate_paths(g, req)
        if not candidates:
            proof.add_explanation("no candidate paths under given constraints")
            proof.result = {
                "feasible": False,
                "status": TraceStatus.NO_PATH.value,
                "n_candidates": 0,
            }
            return FeasibilityResult(
                feasible=False,
                chosen_paths=(),
                binding_constraints=("no_candidate_path",),
                relaxation_suggestions=(
                    "relax max_latency_ms or min capacity demand",
                ),
                proof=proof,
            )

        model = cp_model.CpModel()
        path_vars = [model.NewBoolVar(f"x_{i}") for i in range(len(candidates))]
        if req.require_primary_and_backup:
            model.Add(sum(path_vars) == 2)
        else:
            model.Add(sum(path_vars) == 1)

        # Per-(link, class) capacity constraint.
        # First, declare any as-yet-undeclared link capacities in the book.
        # We gate on `is_declared()` — a declared link with cap=0 is a
        # legit (if pathological) 0-Gbps link; an undeclared link is
        # unknown-cap and needs its physical capacity registered.
        for p in candidates:
            for s in p.segments:
                if not cap_book.is_declared(s.link_id):
                    cap_book.declare_link(s.link_id, s.capacity_gbps)

        # Group candidates by link.
        link_to_paths: dict[str, list[int]] = {}
        for i, p in enumerate(candidates):
            for link_id in _path_link_ids(p):
                link_to_paths.setdefault(link_id, []).append(i)

        # Look up capacities per link so we can compute both headrooms.
        link_physical: dict[str, float] = {}
        for p in candidates:
            for s in p.segments:
                link_physical[s.link_id] = float(s.capacity_gbps)

        # Traffic snapshot lookup. When the caller is using the default
        # book and bootstrap succeeded, we get real numbers. When using an
        # injected `cap_book` in tests, the global traffic_state may not
        # cover these links — in that case we treat operational headroom
        # as UNCONSTRAINED (0.95×physical), which is what the pre-audit
        # behaviour was for those callers. Tests that WANT the operational
        # constraint enforced supply their own traffic snapshots via the
        # module-level `traffic_state()`.
        from src.sim.traffic_state import traffic_state as _traffic_state
        ts = _traffic_state()
        ts_active = ts.is_initialized()

        binding: list[str] = []
        headrooms_by_link: dict[str, LinkHeadrooms] = {}
        demand_scaled = _scale(req.demand_gbps)
        for link_id, idxs in link_to_paths.items():
            physical = link_physical.get(link_id, 0.0)

            # Grab the traffic snapshot iff the traffic state is active.
            # When not active (custom-book test paths), we fabricate a
            # NO_TRAFFIC snapshot at 0 Gbps so the operational headroom
            # becomes the full 95 % ceiling — i.e. the op constraint is
            # inert. This preserves back-compat for tests that inject a
            # custom book without a traffic snapshot.
            if ts_active:
                snap = ts.snapshot_for_link(link_id)
            else:
                from src.sim.traffic_state import LinkTraffic
                snap = LinkTraffic(
                    link_id=link_id, physical_gbps=physical,
                    committed_gbps=cap_book.committed_total_all_tenants(link_id),
                    service_traffic_gbps=0.0, background_traffic_gbps=0.0,
                    current_traffic_gbps=0.0, class_breakdown={},
                    status=TraceStatus.NO_TRAFFIC,
                    at=proof.generated_at, seed=0,
                )

            hr = _link_headrooms(
                link_id=link_id,
                physical_gbps=physical,
                service_class=req.service_class,
                cap_book=cap_book,
                tenant_id=req.tenant_id,
                traffic_snap=snap,
            )
            headrooms_by_link[link_id] = hr

            eff_scaled = _scale(hr.effective_head_gbps)
            if req.require_primary_and_backup:
                # 1:1 protection: OR-indicator y_L for whether the link
                # carries the *active* one of primary/backup.
                y_l = model.NewBoolVar(f"y_{link_id}")
                for i in idxs:
                    model.Add(y_l >= path_vars[i])
                model.Add(demand_scaled * y_l <= eff_scaled)
            else:
                terms = [demand_scaled * path_vars[i] for i in idxs]
                model.Add(sum(terms) <= eff_scaled)

            if hr.effective_head_gbps < req.demand_gbps and len(idxs) == 1:
                # Keep the historical prefix (`link_capacity_class`) — it's
                # part of the API contract read by unblock.py, agents, and
                # explain.py. The finer-grained lens ("class_budget" vs
                # "operational_ceiling" vs "overloaded") is exposed via
                # proof.result["tightest_links"][*].binding_reason.
                binding.append(
                    f"link_capacity_class:{link_id}:{req.service_class}"
                )

        # Diversity constraints — explicit only. Callers wanting SPOF
        # protection set `srlg_diverse=True` or `carrier_diverse=True`.
        # We don't auto-enforce edge-disjointness because 1:1 protection
        # (above) handles capacity correctly even when paths share links.
        n = len(candidates)
        for i in range(n):
            for j in range(i + 1, n):
                pi, pj = candidates[i], candidates[j]
                if req.carrier_diverse and _paths_share_carrier(pi, pj):
                    model.Add(path_vars[i] + path_vars[j] <= 1)
                if req.srlg_diverse and _paths_share_srlg(pi, pj):
                    model.Add(path_vars[i] + path_vars[j] <= 1)

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = CPSAT_TIME_LIMIT_SECONDS
        status = solver.Solve(model)

        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            chosen = tuple(
                candidates[i] for i in range(n) if solver.Value(path_vars[i]) == 1
            )
            proof.add_explanation(
                f"CP-SAT found {len(chosen)} path(s) satisfying BOTH the "
                f"class-budget and operational-ceiling constraints"
            )
            # Emit the tightest headroom on each chosen path so the
            # operator can see how close we are to either ceiling.
            chosen_headrooms = []
            for p in chosen:
                min_eff = min(
                    (headrooms_by_link[s.link_id].effective_head_gbps
                     for s in p.segments
                     if s.link_id in headrooms_by_link),
                    default=None,
                )
                chosen_headrooms.append(min_eff)
            proof.result = {
                "feasible": True,
                "status": TraceStatus.COMPUTED.value,
                "n_candidates": n,
                "n_chosen": len(chosen),
                "chosen_link_ids": [list(_path_link_ids(p)) for p in chosen],
                "chosen_total_latency_ms": [p.total_latency_ms for p in chosen],
                "chosen_bottleneck_gbps": [p.bottleneck_gbps for p in chosen],
                "chosen_effective_headroom_gbps": chosen_headrooms,
            }
            return FeasibilityResult(
                feasible=True,
                chosen_paths=chosen,
                binding_constraints=(),
                relaxation_suggestions=(),
                proof=proof,
            )

        relaxations: list[str] = []
        if req.carrier_diverse:
            relaxations.append("relax carrier_diverse")
        if req.srlg_diverse:
            relaxations.append("relax srlg_diverse")
        if req.max_latency_ms is not None:
            relaxations.append("loosen max_latency_ms")
        relaxations.append("split demand across multiple smaller services")

        # For every link that failed BOTH constraints combined, surface
        # the binding reason ("class_budget" vs "operational_ceiling" vs
        # "overloaded") so the operator sees which lens caused refusal.
        tightest = sorted(
            headrooms_by_link.values(),
            key=lambda h: h.effective_head_gbps,
        )[:5]
        proof.result = {
            "feasible": False,
            "status": TraceStatus.INFEASIBLE.value,
            "n_candidates": n,
            "cp_sat_status": solver.StatusName(status),
            "tightest_links": [
                {
                    "link_id": h.link_id,
                    "physical_gbps": h.physical_gbps,
                    "current_traffic_gbps": h.current_traffic_gbps,
                    "class_head_gbps": h.class_head_gbps,
                    "oper_head_gbps": h.oper_head_gbps,
                    "effective_head_gbps": h.effective_head_gbps,
                    "binding_reason": h.binding_reason,
                    "traffic_status": h.traffic_status,
                } for h in tightest
            ],
        }
        proof.add_explanation(
            "CP-SAT returned INFEASIBLE under the per-class capacity + diversity model"
        )
        return FeasibilityResult(
            feasible=False,
            chosen_paths=(),
            binding_constraints=tuple(binding) or ("aggregate_capacity_or_diversity",),
            relaxation_suggestions=tuple(relaxations),
            proof=proof,
        )


@dataclass
class SellableBwResult:
    """Sellable-bandwidth answer with an explicit status discriminator AND
    a two-lens headroom breakdown.

      * `committed_headroom_gbps`   how much more the CLASS BUDGET can absorb
                                    (bounded by the 95 % all-tenants ceiling)
      * `operational_headroom_gbps` how much more the LIVE TRAFFIC can absorb
                                    (0.95 × physical − current_traffic)
      * `sellable_gbps`             = min of the two = what a new sale can
                                    actually add without violating either.
      * `limiting_reason`           "class_budget" | "operational_ceiling"
                                    | "overloaded" | None (when status ≠
                                    COMPUTED)

    Statuses:
      COMPUTED         sellable_gbps is a real number (possibly 0)
      NO_PATH          sellable_gbps is None (there's no route)
      NO_CLASS_BUDGET  sellable_gbps is None (class weight is 0)
      UNKNOWN          sellable_gbps is None (bootstrap / traffic missing)
    """

    sellable_gbps: float | None
    committed_headroom_gbps: float | None
    operational_headroom_gbps: float | None
    limiting_link_id: str | None
    limiting_reason: str | None
    per_class_sellable: dict[str, float | None]
    per_class_status: dict[str, str]
    status: TraceStatus
    proof: Proof


def solve_sellable_bw(  # noqa: PLR0912, PLR0915
    g: nx.MultiGraph,
    *,
    src: str,
    dst: str,
    service_class: str = "standard",
    redundancy: Literal["none", "edge_disjoint", "srlg_disjoint"] = "edge_disjoint",
    tenant_id: str = "default",
    cap_book: CapacityBook | None = None,
    topology_view: Any | None = None,
) -> SellableBwResult:
    """Walk the graph: max sellable Gbps along the cheapest feasible primary
    path (and backup, if `redundancy` requires one).

    Applies BOTH constraints at every link:

      * class-budget: `remaining_for_class(link, class)` — reservation lens
      * operational : `0.95 × physical − current_traffic` — live-traffic lens

    Reports the minimum across the two, the limiting link, and which lens
    was tight ("class_budget" / "operational_ceiling" / "overloaded").
    """
    from src.solver.bootstrap import BootstrapError, ensure_bootstrapped
    from src.solver.disjoint import edge_disjoint_pairs, srlg_disjoint_pairs

    inputs = {
        "src": src, "dst": dst, "service_class": service_class,
        "redundancy": redundancy, "tenant_id": tenant_id,
    }
    using_default_book = cap_book is None
    if using_default_book:
        try:
            ensure_bootstrapped()
        except BootstrapError as bx:
            with new_proof("solve_sellable_bw", inputs) as proof:
                proof.add_explanation(
                    f"bootstrap failed — cannot compute sellable_bw: {bx}"
                )
                proof.result = {
                    "status": TraceStatus.UNKNOWN.value,
                    "sellable_gbps": None,
                    "bootstrap_error": str(bx),
                }
                return SellableBwResult(
                    sellable_gbps=None,
                    committed_headroom_gbps=None,
                    operational_headroom_gbps=None,
                    limiting_link_id=None,
                    limiting_reason=None,
                    per_class_sellable={},
                    per_class_status={},
                    status=TraceStatus.UNKNOWN,
                    proof=proof,
                )

    cap_book = cap_book or default_book()
    with new_proof("solve_sellable_bw", inputs) as proof:
        _stamp_solver_provenance(proof, view=topology_view, cap_book=cap_book)

        if redundancy == "edge_disjoint":
            pair = edge_disjoint_pairs(g, src, dst)
            paths = tuple(p for p in (pair.primary, pair.backup) if p is not None)
        elif redundancy == "srlg_disjoint":
            pair = srlg_disjoint_pairs(g, src, dst)
            paths = tuple(p for p in (pair.primary, pair.backup) if p is not None)
        else:
            primary_list = k_shortest_feasible(
                g, src, dst, k=1, demand_gbps=0.0,
            )
            paths = tuple(primary_list[:1])

        if not paths:
            proof.add_explanation("no feasible path between endpoints")
            proof.result = {
                "status": TraceStatus.NO_PATH.value,
                "sellable_gbps": None,
                "committed_headroom_gbps": None,
                "operational_headroom_gbps": None,
                "limiting_link_id": None,
                "limiting_reason": None,
                "per_class_sellable": {},
                "n_paths_considered": 0,
            }
            return SellableBwResult(
                sellable_gbps=None,
                committed_headroom_gbps=None,
                operational_headroom_gbps=None,
                limiting_link_id=None,
                limiting_reason=None,
                per_class_sellable={},
                per_class_status={},
                status=TraceStatus.NO_PATH,
                proof=proof,
            )

        # Declare any as-yet-undeclared links (physical cap from segment).
        for p in paths:
            for s in p.segments:
                if not cap_book.is_declared(s.link_id):
                    cap_book.declare_link(s.link_id, s.capacity_gbps)

        # Traffic snapshot lookup — fall back to a NO_TRAFFIC synthetic
        # snap when the state isn't initialised (test-only path). This
        # keeps the operational lens as a no-op for isolated tests while
        # still enforcing it in production.
        from src.sim.traffic_state import LinkTraffic, traffic_state as _traffic_state
        ts = _traffic_state()
        ts_active = ts.is_initialized()

        def _snap_for(lid: str, physical: float):
            if ts_active:
                return ts.snapshot_for_link(lid)
            return LinkTraffic(
                link_id=lid, physical_gbps=physical,
                committed_gbps=cap_book.committed_total_all_tenants(lid),
                service_traffic_gbps=0.0, background_traffic_gbps=0.0,
                current_traffic_gbps=0.0, class_breakdown={},
                status=TraceStatus.NO_TRAFFIC,
                at=proof.generated_at, seed=0,
            )

        # Walk the path(s) and find the tightest link — for the requested
        # class, tracking BOTH the class-budget headroom and the
        # operational headroom independently, then min them.
        target_hr: LinkHeadrooms | None = None
        for p in paths:
            for s in p.segments:
                snap = _snap_for(s.link_id, float(s.capacity_gbps))
                hr = _link_headrooms(
                    link_id=s.link_id,
                    physical_gbps=float(s.capacity_gbps),
                    service_class=service_class,
                    cap_book=cap_book,
                    tenant_id=tenant_id,
                    traffic_snap=snap,
                )
                if target_hr is None or hr.effective_head_gbps < target_hr.effective_head_gbps:
                    target_hr = hr

        assert target_hr is not None

        # Per-class headrooms across the path (also min of both lenses).
        per_class: dict[str, float | None] = {}
        per_class_status: dict[str, str] = {}
        classes_of_interest = {
            "real_time", "critical_data", "business_data",
            "standard", service_class,
        }
        for cls in classes_of_interest:
            cls_min: float | None = None
            for p in paths:
                for s in p.segments:
                    snap = _snap_for(s.link_id, float(s.capacity_gbps))
                    hr = _link_headrooms(
                        link_id=s.link_id,
                        physical_gbps=float(s.capacity_gbps),
                        service_class=cls,
                        cap_book=cap_book,
                        tenant_id=tenant_id,
                        traffic_snap=snap,
                    )
                    if cls_min is None or hr.effective_head_gbps < cls_min:
                        cls_min = hr.effective_head_gbps
            if cls_min is None:
                per_class[cls] = None
                per_class_status[cls] = TraceStatus.UNKNOWN.value
            else:
                per_class[cls] = round(cls_min, 3)
                per_class_status[cls] = TraceStatus.COMPUTED.value

        proof.result = {
            "status": TraceStatus.COMPUTED.value,
            "sellable_gbps": round(target_hr.effective_head_gbps, 3),
            "committed_headroom_gbps": round(target_hr.class_head_gbps, 3),
            "operational_headroom_gbps": round(target_hr.oper_head_gbps, 3),
            "limiting_link_id": target_hr.link_id,
            "limiting_reason": target_hr.binding_reason,
            "per_class_sellable": per_class,
            "per_class_status": per_class_status,
            "n_paths_considered": len(paths),
        }
        proof.add_explanation(
            f"limiting link {target_hr.link_id!r} for class {service_class!r}: "
            f"class_head={target_hr.class_head_gbps:.2f} Gbps, "
            f"oper_head={target_hr.oper_head_gbps:.2f} Gbps, "
            f"binding={target_hr.binding_reason}"
        )
        return SellableBwResult(
            sellable_gbps=round(target_hr.effective_head_gbps, 3),
            committed_headroom_gbps=round(target_hr.class_head_gbps, 3),
            operational_headroom_gbps=round(target_hr.oper_head_gbps, 3),
            limiting_link_id=target_hr.link_id,
            limiting_reason=target_hr.binding_reason,
            per_class_sellable=per_class,
            per_class_status=per_class_status,
            status=TraceStatus.COMPUTED,
            proof=proof,
        )


@dataclass
class RedistributeRequest:
    fixed_demands: tuple[tuple[str, str, float, str], ...]  # (src, dst, gbps, class)
    movable_demands: tuple[tuple[str, str, float, str], ...]
    new_demand: tuple[str, str, float, str] | None
    k_candidates_per_demand: int = 4
    tenant_id: str = "default"


@dataclass
class RedistributeResult:
    feasible: bool
    assignments: tuple[tuple[str, str, float, str, tuple[str, ...]], ...]  # +link_ids
    proof: Proof


def solve_redistribute(  # noqa: PLR0912
    g: nx.MultiGraph,
    req: RedistributeRequest,
) -> RedistributeResult:
    """Re-assign movable demands so the new_demand fits.

    Model: for every movable demand, generate k candidate paths; binary
    `y_{d,p}` selects one path per demand. Capacity sums per (link, class)
    must respect class budgets + already-committed fixed demands. The new
    demand is encoded as an extra movable.
    """
    inputs = {
        "fixed_count": len(req.fixed_demands),
        "movable_count": len(req.movable_demands),
        "new_demand": list(req.new_demand) if req.new_demand else None,
    }
    with new_proof("solve_redistribute", inputs) as proof:
        all_movables = list(req.movable_demands)
        if req.new_demand is not None:
            all_movables.append(req.new_demand)

        # Candidate path lists per movable.
        candidates: list[list[Path]] = []
        for src, dst, gbps, _cls in all_movables:
            paths = k_shortest_feasible(
                g, src, dst, k=req.k_candidates_per_demand, demand_gbps=gbps,
            )
            candidates.append(paths)
            if not paths:
                proof.add_explanation(f"no candidates for demand {src}→{dst}")
                return RedistributeResult(False, (), proof)

        # Per-link committed by fixed demands. We pretend fixed demands take
        # their cheapest path (k=1) — good enough for v2.
        fixed_link_load: dict[tuple[str, str], float] = {}  # (link_id, class) -> gbps
        link_capacity: dict[str, float] = {}
        for src, dst, gbps, cls in req.fixed_demands:
            paths = k_shortest_feasible(g, src, dst, k=1, demand_gbps=gbps)
            if not paths:
                continue
            for s in paths[0].segments:
                link_capacity[s.link_id] = s.capacity_gbps
                fixed_link_load[(s.link_id, cls)] = (
                    fixed_link_load.get((s.link_id, cls), 0.0) + gbps
                )

        model = cp_model.CpModel()
        # y[d][i] = 1 if movable d uses candidate i.
        y: list[list[cp_model.IntVar]] = []
        for d, paths in enumerate(candidates):
            row = [model.NewBoolVar(f"y_{d}_{i}") for i in range(len(paths))]
            model.Add(sum(row) == 1)
            y.append(row)

        # Per-link, per-class capacity.
        link_class_terms: dict[tuple[str, str], list[cp_model.IntVar]] = {}
        for d, paths in enumerate(candidates):
            _src, _dst, gbps, cls = all_movables[d]
            scaled = _scale(gbps)
            for i, p in enumerate(paths):
                for s in p.segments:
                    link_capacity[s.link_id] = s.capacity_gbps
                    link_class_terms.setdefault((s.link_id, cls), []).append(
                        scaled * y[d][i]
                    )

        for (link_id, cls), terms in link_class_terms.items():
            cap = link_capacity.get(link_id, 0.0)
            # Total budget for this class on this link, minus what fixed demands
            # already booked.
            from src.solver.capacity_book import class_budget_gbps
            budget = class_budget_gbps(cls, cap)
            consumed_by_fixed = fixed_link_load.get((link_id, cls), 0.0)
            remaining = max(0.0, budget - consumed_by_fixed)
            model.Add(sum(terms) <= _scale(remaining))

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = CPSAT_TIME_LIMIT_SECONDS
        status = solver.Solve(model)

        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            proof.result = {"feasible": False, "status": solver.StatusName(status)}
            proof.add_explanation("redistribute search infeasible")
            return RedistributeResult(False, (), proof)

        assignments: list[tuple[str, str, float, str, tuple[str, ...]]] = []
        for d, paths in enumerate(candidates):
            chosen = next(
                paths[i] for i in range(len(paths)) if solver.Value(y[d][i]) == 1
            )
            src, dst, gbps, cls = all_movables[d]
            assignments.append(
                (src, dst, gbps, cls, tuple(s.link_id for s in chosen.segments))
            )

        proof.result = {
            "feasible": True,
            "n_movable_assigned": len(assignments),
        }
        proof.add_explanation(
            f"re-assigned {len(req.movable_demands)} movable demands to fit new demand"
        )
        return RedistributeResult(True, tuple(assignments), proof)
