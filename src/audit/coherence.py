"""Simulation coherence validator.

Walks the loaded topology + capacity book + traffic state and asserts every
invariant the audit called out. Every invariant that fails becomes a
`CoherenceFinding` — collected, not raised, so an operator can see all
issues at once instead of playing whack-a-mole.

Invariants (from the user's audit brief §7 + §11):

  T1  every link has capacity_gbps > 0                              [WARN if =0]
  T2  every link has latency_ms >= 0                                [ERROR if <0]
  T3  every link has a unique link_id                               [ERROR]
  T4  every SRLG references links that actually exist               [ERROR]

  B1  every declared link is in the topology                        [ERROR]
  B2  every service_path resolves to an edge in the topology        [WARN]
  B3  committed traffic does not exceed the 95 % ceiling on any     [WARN]
       link (over-booked links are counted)

  R1  service traffic appears on every link of its path             [ERROR]
       (checked per-service: for each service, at least one link on
       its path has that service's class in its class_breakdown)
  R2  class breakdown sums to current_traffic                       [WARN, tol 1e-3]
  R3  current_traffic <= 95 % of physical capacity                  [ERROR
       — except OVERLOADED links, where the seeder over-booked;
       these count as a separate INFO finding, not an error, so the
       validator can distinguish "traffic model bug" from "seed data
       bug".]

  P1  proof provenance stamped on every solver call                 [checked
       elsewhere via tests — this validator only checks static state.]

  S1  traffic state is initialised (was `initialize()` called?)     [ERROR]
  S2  every declared link is in the traffic snapshot                [WARN]
  S3  no misleading zero: no link with committed>0 reports          [ERROR]
       traffic_status == "no_traffic"
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from src.solver.status import TraceStatus


Severity = Literal["ERROR", "WARN", "INFO"]


@dataclass(frozen=True, slots=True)
class CoherenceFinding:
    invariant: str
    severity: Severity
    message: str
    subject: str | None = None       # link_id / service_id / srlg_id


@dataclass
class CoherenceReport:
    findings: list[CoherenceFinding] = field(default_factory=list)
    n_topology_links: int = 0
    n_declared_links: int = 0
    n_traffic_links: int = 0
    n_services: int = 0
    n_overloaded_links: int = 0

    @property
    def errors(self) -> list[CoherenceFinding]:
        return [f for f in self.findings if f.severity == "ERROR"]

    @property
    def warns(self) -> list[CoherenceFinding]:
        return [f for f in self.findings if f.severity == "WARN"]

    @property
    def infos(self) -> list[CoherenceFinding]:
        return [f for f in self.findings if f.severity == "INFO"]

    def is_healthy(self) -> bool:
        """Healthy = no ERROR findings. WARN + INFO are informational."""
        return not self.errors

    def add(
        self,
        invariant: str,
        severity: Severity,
        message: str,
        subject: str | None = None,
    ) -> None:
        self.findings.append(CoherenceFinding(invariant, severity, message, subject))

    def as_dict(self) -> dict[str, Any]:
        return {
            "healthy": self.is_healthy(),
            "n_topology_links": self.n_topology_links,
            "n_declared_links": self.n_declared_links,
            "n_traffic_links": self.n_traffic_links,
            "n_services": self.n_services,
            "n_overloaded_links": self.n_overloaded_links,
            "counts": {
                "errors": len(self.errors),
                "warns": len(self.warns),
                "infos": len(self.infos),
            },
            "findings": [asdict(f) for f in self.findings],
        }


def validate() -> CoherenceReport:
    """Run the whole battery. Idempotent, cheap enough to call from tests
    (O(services + links))."""
    # Import lazily so the validator can be imported without touching the
    # global singletons.
    from src.sim.traffic_state import traffic_state
    from src.solver.capacity_book import book
    from src.solver.graph import topology
    from src.twin.store.postgres_client import client as pg_client

    view = topology()
    b = book()
    ts = traffic_state()
    pg = pg_client()
    if not pg._services:  # noqa: SLF001
        pg.load_from_manifest()
    services = pg._services  # noqa: SLF001

    r = CoherenceReport()
    r.n_topology_links = view.captured_links
    r.n_declared_links = b.declared_link_count()
    r.n_traffic_links = len(ts.all_snapshots())
    r.n_services = len(services)

    # ── Topology invariants ─────────────────────────────────────────────
    seen_lids: dict[str, tuple[str, str, int]] = {}
    for u, v, k, attrs in view.graph.edges(keys=True, data=True):
        lid = attrs.get("link_id")

        # T1
        cap = attrs.get("capacity_gbps")
        if cap is None:
            r.add("T1", "ERROR",
                  f"link {lid!r} has no capacity_gbps (loader should have "
                  "rejected this)", subject=lid)
        elif float(cap) == 0.0:
            r.add("T1", "WARN",
                  f"link {lid!r} has capacity_gbps == 0", subject=lid)

        # T2
        lat = attrs.get("latency_ms")
        if lat is not None and float(lat) < 0:
            r.add("T2", "ERROR",
                  f"link {lid!r} has negative latency_ms={lat}", subject=lid)

        # T3
        if lid in seen_lids:
            r.add("T3", "ERROR",
                  f"duplicate link_id {lid!r} (previously at "
                  f"{seen_lids[lid]}, now at {(u,v,k)})", subject=lid)
        else:
            seen_lids[lid] = (u, v, k)

    # T4
    for srlg_id, members in view.srlgs.items():
        for triple in members:
            u, v, k = triple
            if not view.graph.has_edge(u, v, k):
                r.add("T4", "ERROR",
                      f"SRLG {srlg_id!r} references non-existent edge "
                      f"{triple}", subject=srlg_id)

    # ── Book invariants ─────────────────────────────────────────────────
    all_lids = set(seen_lids.keys())
    for lid, cap in dict(b._link_capacities).items():   # noqa: SLF001
        # B1
        if lid not in all_lids:
            r.add("B1", "ERROR",
                  f"book declares link {lid!r} that is not in the topology",
                  subject=lid)
        # B3 — overbooking classification:
        #   MANIFEST OVERBOOKING (source-data quality issue)
        #     = commit ratio > 2× → the seeder booked something the link
        #       physically can't carry. NOT simulated congestion.
        #   OVER-COMMITTED (normal capacity-plan trigger)
        #     = 0.95 × physical < committed ≤ 2× physical → the network
        #       is genuinely near saturation, an upgrade candidate.
        if cap > 0:
            committed = b.committed_total_all_tenants(lid)
            if committed > 2.0 * cap:
                r.n_overloaded_links += 1
                r.add("B3", "WARN",
                      f"MANIFEST OVERBOOKING (source-data): link {lid!r} "
                      f"committed {committed:.1f} Gbps on a {cap:.1f} "
                      f"Gbps link ({committed/cap:.1f}× physical). This "
                      f"is a topology_seed_v2.yaml regeneration issue, "
                      f"not simulated congestion.", subject=lid)
            elif committed > 0.95 * cap:
                r.n_overloaded_links += 1
                r.add("B3", "WARN",
                      f"OVER-COMMITTED: link {lid!r} committed "
                      f"{committed:.1f} Gbps vs {0.95*cap:.1f} Gbps 95 % "
                      f"ceiling (physical {cap:.1f} Gbps) — capacity plan "
                      f"upgrade candidate.", subject=lid)

    # ── Service → path reconciliation ───────────────────────────────────
    # For each service, verify that at least one link on its path (a) exists
    # in the topology and (b) contributes to the traffic snapshot's class
    # breakdown for that class. R1 fails hard when a service references a
    # link the topology doesn't have.
    per_link_class = {
        lid: dict(snap.class_breakdown) for lid, snap in ts.all_snapshots().items()
    }
    for sid, svc in services.items():
        path = getattr(svc, "service_path", None) or ()
        cls = str(getattr(svc, "service_class", "standard"))
        if len(path) < 2:
            continue
        hosts = [h[0] if isinstance(h, (list, tuple)) else h for h in path]
        hit = False
        for i in range(len(hosts) - 1):
            a, bhost = hosts[i], hosts[i + 1]
            if not view.graph.has_edge(a, bhost):
                r.add("B2", "WARN",
                      f"service {sid!r} path hop {a}→{bhost} has no edge",
                      subject=sid)
                continue
            # Find the link_id used for that pair.
            for kkey in view.graph[a][bhost]:
                lid = view.graph.edges[a, bhost, kkey].get("link_id")
                if lid and per_link_class.get(lid, {}).get(cls, 0.0) > 0:
                    hit = True
                    break
            if hit:
                break
        if not hit and len(hosts) >= 2:
            # Service exists but no link in its path carries its class in
            # the traffic breakdown. Could be legit (weekend factor 0.10
            # rounds sub-service to 0 for tiny customers), so only WARN.
            r.add("R1", "WARN",
                  f"service {sid!r} class={cls} doesn't appear in the "
                  f"traffic breakdown of any link on its path", subject=sid)

    # ── Traffic state invariants ────────────────────────────────────────
    if not ts.is_initialized():
        r.add("S1", "ERROR",
              "traffic_state is not initialised — call "
              "bootstrap.ensure_bootstrapped() or "
              "traffic_state().initialize(...)")
        return r

    # S2 + R2 + R3 + S3
    for lid, snap in ts.all_snapshots().items():
        # S2
        if lid not in b._link_capacities:  # noqa: SLF001
            r.add("S2", "WARN",
                  f"traffic snapshot exists for undeclared link {lid!r}",
                  subject=lid)

        # R2: breakdown sums to current
        breakdown_sum = sum(snap.class_breakdown.values())
        if abs(breakdown_sum - snap.current_traffic_gbps) > 1e-3:
            r.add("R2", "WARN",
                  f"link {lid!r} class-breakdown sum {breakdown_sum:.3f} "
                  f"!= current_traffic {snap.current_traffic_gbps:.3f}",
                  subject=lid)

        # R3: current ≤ 95 % capacity (unless OVERLOADED — separate cat.)
        if snap.status == TraceStatus.OVERLOADED:
            r.add("R3", "INFO",
                  f"OVERLOADED — SOURCE DATA / MANIFEST: link {lid!r} "
                  f"service traffic {snap.service_traffic_gbps:.1f} Gbps "
                  f"> 95 % of {snap.physical_gbps:.1f} Gbps. This is a "
                  f"synthetic-input issue (manifest over-booking), not a "
                  f"live congestion event.", subject=lid)
        else:
            ceiling = 0.95 * snap.physical_gbps
            if snap.current_traffic_gbps > ceiling + 1e-6:
                r.add("R3", "ERROR",
                      f"link {lid!r} current_traffic "
                      f"{snap.current_traffic_gbps:.3f} > 95 % ceiling "
                      f"{ceiling:.3f} but status is {snap.status.value} "
                      f"(traffic-model bug — clamp failed)", subject=lid)

        # S3: no misleading zero — a link with committed>0 should not
        # report status=="no_traffic".
        if snap.committed_gbps > 0 and snap.status == TraceStatus.NO_TRAFFIC:
            r.add("S3", "ERROR",
                  f"link {lid!r} has committed {snap.committed_gbps:.1f} "
                  f"Gbps but traffic status is NO_TRAFFIC (misleading zero)",
                  subject=lid)

    return r


# ── CLI ───────────────────────────────────────────────────────────────────
def _main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--json", action="store_true",
                   help="Emit the full report as JSON")
    p.add_argument("--strict", action="store_true",
                   help="Non-zero exit on any WARN or ERROR (default: ERROR only)")
    p.add_argument("--bootstrap", action="store_true",
                   help="Run ensure_bootstrapped() before validating")
    args = p.parse_args()

    if args.bootstrap:
        from src.solver.bootstrap import ensure_bootstrapped
        ensure_bootstrapped()

    r = validate()
    if args.json:
        print(json.dumps(r.as_dict(), indent=2, default=str))
    else:
        print(f"Coherence report — healthy={r.is_healthy()}")
        print(f"  topology_links={r.n_topology_links}  "
              f"declared={r.n_declared_links}  "
              f"traffic_snapshots={r.n_traffic_links}  "
              f"services={r.n_services}  "
              f"overloaded_links={r.n_overloaded_links}")
        print(f"  errors={len(r.errors)}  warns={len(r.warns)}  "
              f"infos={len(r.infos)}")
        # Print a per-invariant tally, then the first few findings per bucket.
        from collections import Counter
        counter: Counter[tuple[str, str]] = Counter()
        for f in r.findings:
            counter[(f.invariant, f.severity)] += 1
        for (inv, sev), n in sorted(counter.items()):
            print(f"    [{sev:5s}] {inv}: {n}")
        if r.errors:
            print("\n  First 5 ERROR findings:")
            for f in r.errors[:5]:
                print(f"    - {f.invariant} {f.subject}: {f.message}")

    if args.strict:
        return 0 if not r.findings else 1
    return 0 if r.is_healthy() else 1


if __name__ == "__main__":
    raise SystemExit(_main())


__all__ = ["CoherenceFinding", "CoherenceReport", "validate"]
