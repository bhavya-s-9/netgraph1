"""Per-service-class impact rules (Iter 10 B6).

Translates a service's `service_class` (from A5 taxonomy) into the
go/no-go thresholds the Customer Ops + Planning agents apply when
projecting impact. The same data lives in `data/service_classes.yaml`
(Side A T3); this module is the read-side wrapper that returns
algorithm-friendly `ServiceClassImpact` records.

Reasoning rationale per class is cited inline so the agent narrator can
quote the standard (RFC / 3GPP / ITU-T) in its Final Verdict.
"""

from __future__ import annotations

from src.sim.bss.service_classes import load_service_classes
from src.twin.algorithms.types import ServiceClassImpact

# Failover-tolerance defaults. Tuned per RFC 4594 / 3GPP TS 23.501:
# - Conversational voice / URLLC: < 1s failover acceptable; > 1s
#   triggers SLA breach (3GPP 5QI 1 + RFC 4594 telephony).
# - Streaming / VOD: 5s acceptable (CDN buffering).
# - Bulk / IOT: 30s tolerance (best-effort).
_TOLERATES_FAILOVER: dict[str, tuple[bool, float, str]] = {
    "5G_BACKHAUL": (
        False, 1.0,
        "3GPP TS 23.501 §5.7.4 5QI 1 PDB ≤100ms; failover > 1s breaches PDB."
    ),
    "BROADCAST_VIDEO": (
        False, 1.0,
        "SMPTE ST 2110 requires sub-frame timing; > 1s breaks live feed."
    ),
    "MPLS_L3VPN": (
        True, 5.0,
        "RFC 4364 IP VPNs typically tolerate 5s reroute (operator SLA)."
    ),
    "CDN": (
        True, 5.0,
        "RFC 4594 §4.4 streaming class; buffering absorbs ≤5s reroute."
    ),
    "ENTERPRISE_DIA": (
        True, 10.0,
        "DIA SLAs typically 99.9% availability; 10s reroute well inside."
    ),
    "INTERNET_TRANSIT": (
        True, 30.0,
        "Best-effort transit; BGP reconvergence dominates (RFC 4271)."
    ),
    "IOT_TELEMETRY": (
        True, 60.0,
        "RFC 7228 constrained-node retry budgets ≥60s; reroute invisible."
    ),
}


def impact_for(service_class: str) -> ServiceClassImpact:
    """Look up impact thresholds + failover tolerance for a class."""
    classes = load_service_classes()
    cls = classes.get(service_class)
    if cls is None:
        raise KeyError(f"unknown service_class: {service_class!r}")

    profile = cls.get("sensitivity_profile") or {}
    tolerates, budget, rationale = _TOLERATES_FAILOVER.get(
        service_class, (True, 30.0, "default best-effort policy"),
    )

    return ServiceClassImpact(
        service_class=service_class,
        breach_threshold_latency_ms=profile.get("latency_critical_ms"),
        breach_threshold_loss_pct=profile.get("loss_critical_pct"),
        tolerates_failover=tolerates,
        failover_budget_seconds=budget,
        rationale=rationale,
    )


def all_impact_rules() -> dict[str, ServiceClassImpact]:
    """Return the full set keyed by class name — useful for table renders."""
    classes = load_service_classes()
    return {name: impact_for(name) for name in classes}


__all__ = ["all_impact_rules", "impact_for"]
