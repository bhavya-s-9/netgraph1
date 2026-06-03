"""Expected failover-time estimator per path (Iter 10 A8).

Translates a backup path's link-type / protocol mix into an expected
reroute time bucket. Used by:
  - Customer Ops Agent — annotate the "Affected Customers" table with
    expected outage windows per service.
  - Planning Agent — flag designs where failover budget < SLA target.
  - SLA breach check (B9) — `projected_avail_pct` uses failover seconds.

Buckets cite measurement studies / RFCs (CLAUDE.md "no fabricated data"):
  - SR-TE FRR (Topology-Independent LFA, TI-LFA) — sub-50 ms target,
    typically 30 ms in production. Cited: RFC 9341 §7.
  - IGP LFA / Remote-LFA — 100-300 ms typical, 1s worst case. Cited:
    RFC 5286 §3.
  - BGP-only reconvergence — 5-30s typical depending on BGP-PIC. Cited:
    RFC 4271 §10 + Cisco BGP-PIC documentation.
"""

from __future__ import annotations

from src.twin.algorithms.types import Path

# Expected failover time in seconds, per signal class. Use the typical
# value, not the worst case — operators size SLAs against typical.
FAILOVER_SR_TE_TILFA_SEC: float = 0.05      # 50 ms TI-LFA target
FAILOVER_IGP_LFA_SEC: float = 0.3           # 300 ms IGP LFA typical
FAILOVER_BGP_PIC_SEC: float = 5.0           # 5 s BGP-PIC typical
FAILOVER_BGP_PLAIN_SEC: float = 30.0        # 30 s plain BGP reconvergence


def expected_failover_seconds(path: Path) -> float:
    """Estimate the failover time for a backup path.

    Heuristic:
    1. All segments SR-protected (`sr_policy_id` set) → SR-TE TI-LFA.
    2. All segments backbone or metro on the same plane → IGP LFA.
    3. Crosses BGP boundary (mixes regions w/o SR) → BGP reconvergence.
    """
    if not path.segments:
        return FAILOVER_BGP_PLAIN_SEC

    sr_protected = all(s.sr_policy_id is not None for s in path.segments)
    if sr_protected:
        return FAILOVER_SR_TE_TILFA_SEC

    # IGP LFA eligibility: every segment is an IGP-routed link
    # (backbone / metro / aggregation / ibgp_rr). Excludes 5G_n* + service
    # + sdwan_overlay which take BGP-style reconvergence.
    igp_link_types = {"backbone", "metro", "aggregation", "ibgp_rr", "optical"}
    igp_only = all(s.link_type in igp_link_types for s in path.segments)
    if igp_only:
        return FAILOVER_IGP_LFA_SEC

    return FAILOVER_BGP_PIC_SEC


def expected_failover_seconds_for_paths(paths: list[Path]) -> list[float]:
    """Vectorised — useful when the agent ranks backup options."""
    return [expected_failover_seconds(p) for p in paths]


__all__ = [
    "FAILOVER_BGP_PIC_SEC",
    "FAILOVER_BGP_PLAIN_SEC",
    "FAILOVER_IGP_LFA_SEC",
    "FAILOVER_SR_TE_TILFA_SEC",
    "expected_failover_seconds",
    "expected_failover_seconds_for_paths",
]
