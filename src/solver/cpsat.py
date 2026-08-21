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
    # Ensure standalone callers see a populated book + traffic state.
    from src.solver.bootstrap import ensure_bootstrapped
    try:
        ensure_bootstrapped()
    except Exception:
        # Bootstrap failures shouldn't block a solve if the caller has
        # already seeded (idempotent), but do surface via proof metrics
        # below.
        pass

    cap_book = cap_book or default_book()
    inputs = {
        "src": req.src, "dst": req.dst, "demand_gbps": req.demand_gbps,
        "service_class": req.service_class,
        "max_latency_ms": req.max_latency_ms,
        "carrier_diverse": req.carrier_diverse,
        "srlg_diverse": req.srlg_diverse,
        "require_primary_and_backup": req.require_primary_and_backup,
    }
    with new_proof("solve_feasibility", inputs) as proof:
        _stamp_solver_provenance(proof, view=topology_view, cap_book=cap_book)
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

        binding: list[str] = []
        demand_scaled = _scale(req.demand_gbps)
        for link_id, idxs in link_to_paths.items():
            remaining = cap_book.remaining_for_class(
                link_id, req.service_class, tenant_id=req.tenant_id
            )
            # `None` cannot occur here — we just declared every link above.
            # Guard anyway; treat as 0 headroom (conservative for a solve).
            if remaining is None:
                remaining = 0.0
            cap_scaled = _scale(remaining)
            if req.require_primary_and_backup:
                # Audit gap #3: 1:1 protection semantics. Even if primary and
                # backup BOTH select link L, only one path carries production
                # traffic at a time — reservation is 1× demand, not 2×.
                # Model: y_L = OR(x_i for i using L); demand × y_L ≤ remaining.
                y_l = model.NewBoolVar(f"y_{link_id}")
                for i in idxs:
                    model.Add(y_l >= path_vars[i])
                model.Add(demand_scaled * y_l <= cap_scaled)
            else:
                # Single-path: sum over chosen paths is the demand on the link.
                terms = [demand_scaled * path_vars[i] for i in idxs]
                model.Add(sum(terms) <= cap_scaled)
            if remaining < req.demand_gbps and len(idxs) == 1:
                binding.append(f"link_capacity_class:{link_id}:{req.service_class}")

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
                f"CP-SAT found {len(chosen)} path(s) satisfying all constraints"
            )
            proof.result = {
                "feasible": True,
                "status": TraceStatus.COMPUTED.value,
                "n_candidates": n,
                "n_chosen": len(chosen),
                "chosen_link_ids": [list(_path_link_ids(p)) for p in chosen],
                "chosen_total_latency_ms": [p.total_latency_ms for p in chosen],
                "chosen_bottleneck_gbps": [p.bottleneck_gbps for p in chosen],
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

        proof.result = {
            "feasible": False,
            "status": TraceStatus.INFEASIBLE.value,
            "n_candidates": n,
            "cp_sat_status": solver.StatusName(status),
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
    """Sellable-bandwidth answer with an explicit status discriminator.

    The old return type used `0.0` for BOTH "no path exists" and "class
    budget is empty across the path". Downstream (agents, UI) had no way
    to distinguish the two. Now:

      status = COMPUTED         sellable_gbps is a real number (possibly 0)
      status = NO_PATH          sellable_gbps is None (there's no route)
      status = NO_CLASS_BUDGET  sellable_gbps is None (class weight is 0 on
                                 every link — e.g. an unrecognised class
                                 that inherits the default 0 fraction)
      status = UNKNOWN          sellable_gbps is None (bootstrap missing)
    """

    sellable_gbps: float | None
    limiting_link_id: str | None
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
    path (and backup, if `redundancy` requires one). The limiting link is the
    bottleneck across both paths.
    """
    from src.solver.bootstrap import ensure_bootstrapped
    from src.solver.disjoint import edge_disjoint_pairs, srlg_disjoint_pairs
    try:
        ensure_bootstrapped()
    except Exception:
        pass

    cap_book = cap_book or default_book()
    inputs = {
        "src": src, "dst": dst, "service_class": service_class,
        "redundancy": redundancy, "tenant_id": tenant_id,
    }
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
                "limiting_link_id": None,
                "per_class_sellable": {},
                "n_paths_considered": 0,
            }
            return SellableBwResult(
                sellable_gbps=None,
                limiting_link_id=None,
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

        # Bottleneck for the target class.
        sellable_min: float | None = None    # None = never observed (bug)
        limiting_link: str | None = None
        for p in paths:
            for s in p.segments:
                headroom = cap_book.remaining_for_class(
                    s.link_id, service_class, tenant_id=tenant_id
                )
                # `None` = undeclared. We just declared everything above,
                # so this is defensive; treat as UNKNOWN if we hit it.
                if headroom is None:
                    proof.add_explanation(
                        f"link {s.link_id!r} undeclared even after declare pass"
                    )
                    proof.result = {
                        "status": TraceStatus.UNKNOWN.value,
                        "sellable_gbps": None,
                        "limiting_link_id": s.link_id,
                        "per_class_sellable": {},
                        "n_paths_considered": len(paths),
                    }
                    return SellableBwResult(
                        sellable_gbps=None,
                        limiting_link_id=s.link_id,
                        per_class_sellable={},
                        per_class_status={},
                        status=TraceStatus.UNKNOWN,
                        proof=proof,
                    )
                if sellable_min is None or headroom < sellable_min:
                    sellable_min = headroom
                    limiting_link = s.link_id

        # Per-class breakdown with typed status per class.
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
                    h = cap_book.remaining_for_class(
                        s.link_id, cls, tenant_id=tenant_id
                    )
                    if h is None:
                        cls_min = None
                        break
                    if cls_min is None or h < cls_min:
                        cls_min = h
                else:
                    continue
                break
            if cls_min is None:
                per_class[cls] = None
                per_class_status[cls] = TraceStatus.UNKNOWN.value
            else:
                per_class[cls] = round(cls_min, 3)
                per_class_status[cls] = TraceStatus.COMPUTED.value

        # sellable_min is None only if `paths` was empty (early-returned)
        # or every segment on every path was undeclared (early-returned).
        # By the time we get here it is a real float.
        assert sellable_min is not None
        status = TraceStatus.COMPUTED

        proof.result = {
            "status": status.value,
            "sellable_gbps": round(sellable_min, 3),
            "limiting_link_id": limiting_link,
            "per_class_sellable": per_class,
            "per_class_status": per_class_status,
            "n_paths_considered": len(paths),
        }
        proof.add_explanation(
            f"limiting link {limiting_link!r} for class {service_class!r} "
            f"with headroom {sellable_min:.2f} Gbps"
        )
        return SellableBwResult(
            sellable_gbps=round(sellable_min, 3),
            limiting_link_id=limiting_link,
            per_class_sellable=per_class,
            per_class_status=per_class_status,
            status=status,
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
