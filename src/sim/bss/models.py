"""Customer + Service frozen models."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

CustomerTier = Literal["premium", "business", "standard"]
ChurnRisk = Literal["Low", "Medium", "High"]
PaymentStatus = Literal["current", "30d_overdue", "60d_overdue", "dispute"]
Currency = Literal["EUR", "USD", "GBP", "CHF", "SGD", "JPY", "AUD"]
Region = Literal["EMEA", "Americas", "APAC"]


@dataclass(frozen=True, slots=True)
class Customer:
    id: str
    name: str
    industry: str
    tier: CustomerTier
    region: Region
    currency: Currency
    headquarters_pop: str
    contract_years: int
    churn_risk: ChurnRisk
    nps_score: int
    payment_status: PaymentStatus
    tickets_last_quarter: int
    expansion_signals: str
    is_anchor: bool
    secondary_pops: tuple[str, ...] = field(default_factory=tuple)  # background customers get 1-2 secondaries


@dataclass(frozen=True, slots=True)
class ContractedSLA:
    availability_pct_monthly: float | None
    mttr_business_hours: int | None
    latency_ms_p95_intracontinental: float | None
    latency_ms_p95_intercontinental: float | None
    packet_loss_pct_monthly_max: float | None
    jitter_ms_max: float | None
    delivery_credit_pct_per_breach: float
    service_credit_cap_pct_monthly: float
    service_credit_cap_pct_annual: float
    first_hour_rate_multiplier: float
    subsequent_hour_rate_multiplier: float
    customer_credit_multiplier: float = 1.0
    dispute_window_days: int = 30
    excluded_event_types: tuple[str, ...] = field(default_factory=tuple)
    change_notification_required: bool = False


@dataclass(frozen=True, slots=True)
class CarrierConstraint:
    """Per-service carrier preferences declared by customer contract.

    must_use: only carriers in this set are allowed on the path
    must_avoid: never these carriers (sanctions, bad relationship, etc.)
    require_diversity: primary + backup paths must have disjoint carrier sets
    """

    must_use: tuple[str, ...] = ()
    must_avoid: tuple[str, ...] = ()
    require_diversity: bool = False


SegmentKind = Literal[
    "local_loop_a",      # customer site A → POP A (last-mile)
    "in_country_metro",  # POP A → POP X within same country
    "backbone",          # international wholesale segment
    "local_loop_b",      # POP B → customer site B (last-mile)
]


@dataclass(frozen=True, slots=True)
class PathSegment:
    """One segment of a service's end-to-end path.

    Multi-carrier reality: a service from Mumbai to Singapore might be
    [jio last-mile → tata international → singtel last-mile] — three carriers,
    one service, one SLA promise to the customer.

    `topology_link_id` cross-references this carrier-level segment back to a
    concrete topology link (only populated for local_loop_a/local_loop_b when
    a matching branch_ce local-loop is found). Lets callers join the two
    parallel representations (BSS carrier metadata vs real topology hop).
    """

    kind: SegmentKind
    carrier: str       # wholesale carrier id OR local incumbent provider id
    from_pop: str | None  # None for customer-site endpoints
    to_pop: str | None
    capacity_gbps: float
    estimated_latency_ms: float
    topology_link_id: str = ""


@dataclass(frozen=True, slots=True)
class Service:
    id: str
    customer_id: str
    product_id: str
    service_class: str
    overlay_class: str | None
    commercial_tier: CustomerTier
    bandwidth_gbps: float
    endpoint_a_pop: str
    endpoint_b_pop: str
    monthly_recurring_charge_eur: float
    currency: Currency
    activation_date: date
    contract_end_date: date
    contracted_sla: ContractedSLA
    dscp_mark: str = ""              # critique fix — stamped from service_class
    dscp_value: int = 0
    overlay_dscp_mark: str = ""      # overlay-class additional DSCP if applicable
    overlay_dscp_value: int = 0
    vrf_id: str = ""                 # MPLS L3VPN per-customer VRF id
    route_distinguisher: str = ""    # RD in <ASN>:<unique> format
    service_path: tuple[tuple[str, str], ...] = field(default_factory=tuple)  # [(device, interface), ...]
    path_segments: tuple[PathSegment, ...] = field(default_factory=tuple)     # multi-carrier breakdown
    carrier_constraints: CarrierConstraint = field(default_factory=CarrierConstraint)


__all__ = [
    "CarrierConstraint",
    "ChurnRisk",
    "ContractedSLA",
    "Currency",
    "Customer",
    "CustomerTier",
    "PathSegment",
    "PaymentStatus",
    "Region",
    "SegmentKind",
    "Service",
]
