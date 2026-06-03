"""Deterministic generator for customers + services + branch SDWAN_EDGE.

Per `docs_netgraph/01-bss_generator.md`. Produces ~1800 customers, 1-5
services per active/trial customer, and one SDWAN_EDGE device per customer
branch (~700 fleet-wide).

Inputs: a built Topology + IpBgpPlan (so service paths can be computed).
Output: a `BssBundle` (immutable snapshot) consumed by:
- Postgres `customers` / `services` writes (Iter 1.13)
- TMF-629 / TMF-638 reads (Iter 4)
- Customer Ops Agent (Iter 6)
"""

from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Final, TypeVar

if TYPE_CHECKING:
    import networkx as nx

from src.sim.bss.models import (
    ContactMethod,
    ContractState,
    Customer,
    Language,
    Region,
    Service,
    ServiceType,
    SlaTier,
)
from src.sim.bss.names import synth_customer_name
from src.sim.bss.service_classes import (
    sensitivity_profile_for,
    service_type_to_class,
)
from src.sim.path_engine import build_graph, disjoint_pair
from src.sim.topology.builder import Topology
from src.sim.topology.cities import by_region as sites_by_region
from src.sim.topology.ip_plan import IpBgpPlan
from src.sim.topology.models import TopoLink

_T = TypeVar("_T")

TARGET_CUSTOMERS: Final[int] = 1800

# --- Distributions per docs_netgraph/01-bss_generator.md -------------------

REGION_WEIGHTS: Final[tuple[tuple[Region, int], ...]] = (
    ("EMEA", 60), ("Americas", 20), ("APAC", 20),
)

COUNTRY_PER_REGION: Final[dict[Region, tuple[tuple[str, int], ...]]] = {
    "EMEA": (
        ("FR", 25), ("DE", 20), ("UK", 15), ("ES", 10), ("IT", 10),
        ("NL", 8), ("SE", 6), ("ZA", 3), ("AE", 3),
    ),
    "Americas": (("US", 75), ("CA", 20), ("MX", 5)),
    "APAC": (
        ("JP", 25), ("SG", 15), ("AU", 15), ("KR", 15), ("IN", 15),
        ("CN", 10), ("VN", 5),
    ),
}

COUNTRY_LANGUAGE: Final[dict[str, Language]] = {
    "FR": "fr", "DE": "de", "UK": "en", "ES": "es", "IT": "en",
    "NL": "en", "SE": "en", "ZA": "en", "AE": "en",
    "US": "en", "CA": "en", "MX": "es",
    "JP": "ja", "SG": "en", "AU": "en", "KR": "en",
    "IN": "en", "CN": "zh", "VN": "en",
}

SLA_TIER_WEIGHTS: Final[tuple[tuple[SlaTier, int], ...]] = (
    ("gold", 10), ("silver", 30), ("bronze", 60),
)

CONTRACT_STATE_WEIGHTS: Final[tuple[tuple[ContractState, int], ...]] = (
    ("active", 85), ("trial", 7), ("suspended", 5), ("churned", 3),
)

# Contact method bundles + weights
CONTACT_BUNDLES: Final[tuple[tuple[tuple[ContactMethod, ...], int], ...]] = (
    (("email",), 30),
    (("email", "sms"), 40),
    (("email", "sms", "voice"), 25),
    (("voice",), 5),
)

# NPS distributions per tier
NPS_PARAMS: Final[dict[SlaTier, tuple[int, int]]] = {
    "gold": (45, 15),
    "silver": (20, 20),
    "bronze": (0, 25),
}

# Monthly contract €: log-normal-ish range per tier.
CONTRACT_EUR_RANGE: Final[dict[SlaTier, tuple[int, int]]] = {
    "gold": (50_000, 500_000),
    "silver": (5_000, 50_000),
    "bronze": (200, 5_000),
}

SLA_AVAIL_TARGET: Final[dict[SlaTier, float]] = {
    "gold": 0.9999,
    "silver": 0.999,
    "bronze": 0.995,
}

# Services per customer per tier (count weighted).
SERVICES_PER_TIER: Final[dict[SlaTier, tuple[tuple[int, int], ...]]] = {
    "gold": ((1, 5), (2, 15), (3, 30), (4, 30), (5, 20)),
    "silver": ((1, 40), (2, 40), (3, 20)),
    "bronze": ((1, 100),),
}

SERVICE_TYPE_WEIGHTS: Final[tuple[tuple[ServiceType, int], ...]] = (
    ("MPLS_L3VPN", 30), ("Broadband", 25), ("5G_eMBB", 15),
    ("DIA", 10), ("MPLS_L2VPN", 8), ("5G_URLLC", 5),
    ("IPsec_VPN", 5), ("5G_mMTC", 2),
)

# Bandwidth ranges (Gbps) per service type. Log-uniform sampling.
BANDWIDTH_RANGE_GBPS: Final[dict[ServiceType, tuple[float, float]]] = {
    "MPLS_L3VPN": (0.01, 10.0),
    "MPLS_L2VPN": (0.1, 10.0),
    "Broadband": (0.05, 1.0),
    "DIA": (0.1, 100.0),
    "IPsec_VPN": (0.01, 1.0),
    "5G_eMBB": (0.1, 1.0),
    "5G_URLLC": (0.05, 0.5),
    "5G_mMTC": (0.001, 0.01),
}

# Latency targets (ms) per service type, None = best effort.
LATENCY_TARGET_MS: Final[dict[ServiceType, float | None]] = {
    "MPLS_L3VPN": 50, "MPLS_L2VPN": 50, "Broadband": None,
    "DIA": 100, "IPsec_VPN": None, "5G_eMBB": 30,
    "5G_URLLC": 10, "5G_mMTC": None,
}

# URLLC + mMTC restricted to enterprise (gold/silver).
ENTERPRISE_ONLY: Final[frozenset[ServiceType]] = frozenset({"5G_URLLC", "5G_mMTC"})


def _weighted_choice(rng: random.Random, items: tuple[tuple[_T, int], ...]) -> _T:
    values, weights = zip(*items, strict=False)
    return rng.choices(list(values), weights=list(weights), k=1)[0]  # type: ignore[no-any-return]


@dataclass(frozen=True, slots=True)
class BssBundle:
    """Immutable BSS snapshot derived from a Topology."""

    customers: tuple[Customer, ...]
    services: tuple[Service, ...]
    sdwan_edges: tuple[str, ...]   # hostnames of generated SDWAN_EDGE devices
    customers_by_id: dict[str, Customer] = field(default_factory=dict)
    services_by_id: dict[str, Service] = field(default_factory=dict)


def _customer_id(rng: random.Random) -> str:
    raw = rng.getrandbits(64).to_bytes(8, "big")
    return "cust_" + hashlib.blake2b(raw, digest_size=4).hexdigest()


def _service_id(customer_id: str, idx: int) -> str:
    h = hashlib.blake2b(f"{customer_id}|{idx}".encode(), digest_size=4).hexdigest()
    return f"svc_{h}"


def _sample_bandwidth(svc_type: ServiceType, rng: random.Random) -> float:
    lo, hi = BANDWIDTH_RANGE_GBPS[svc_type]
    log_lo, log_hi = math.log(lo), math.log(hi)
    return round(math.exp(rng.uniform(log_lo, log_hi)), 4)


def _sample_contract_eur(tier: SlaTier, rng: random.Random) -> float:
    lo, hi = CONTRACT_EUR_RANGE[tier]
    log_lo, log_hi = math.log(lo), math.log(hi)
    return round(math.exp(rng.uniform(log_lo, log_hi)), 2)


def _pick_ingress_egress(
    customer: Customer,
    topology: Topology,
    rng: random.Random,
) -> tuple[str, str]:
    """Pick a CE (or SDWAN_EDGE proxy) at customer's region as ingress, plus a
    remote CE in any other site as egress."""
    candidates = [
        d for d in topology.devices
        if d.role in ("CE", "VCPE", "PE") and d.region == customer.region
    ]
    if not candidates:
        candidates = [d for d in topology.devices if d.role in ("CE", "VCPE", "PE")]
    ingress = rng.choice(candidates).hostname

    # Egress: prefer a different site
    egress_pool = [
        d for d in topology.devices
        if d.role in ("CE", "VCPE", "PE")
        and d.hostname != ingress
    ]
    egress = rng.choice(egress_pool).hostname if egress_pool else ingress
    return ingress, egress


def _build_customer(rng: random.Random, idx: int) -> Customer:
    region: Region = _weighted_choice(rng, REGION_WEIGHTS)
    country = _weighted_choice(rng, COUNTRY_PER_REGION[region])
    base_lang = COUNTRY_LANGUAGE.get(country, "en")
    # 10% multinational override to "en"
    language: Language = "en" if rng.random() < 0.10 else base_lang
    sla_tier: SlaTier = _weighted_choice(rng, SLA_TIER_WEIGHTS)
    contract_state: ContractState = _weighted_choice(rng, CONTRACT_STATE_WEIGHTS)
    contact: tuple[ContactMethod, ...] = _weighted_choice(rng, CONTACT_BUNDLES)
    if sla_tier == "gold" and "voice" not in contact:
        contact = (*contact, "voice")
    if sla_tier == "bronze" and "voice" in contact and contact != ("voice",):
        contact = tuple(m for m in contact if m != "voice")
    mu, sigma = NPS_PARAMS[sla_tier]
    nps = max(-100, min(100, int(rng.gauss(mu, sigma))))
    eur = _sample_contract_eur(sla_tier, rng)
    cust_id = _customer_id(rng)
    name = synth_customer_name(rng, region)
    return Customer(
        id=cust_id,
        name=name,
        region=region,
        country=country,
        language=language,
        sla_tier=sla_tier,
        contact_methods=contact,
        contract_state=contract_state,
        current_nps=nps,
        contract_monthly_eur=eur,
    )


def _build_link_index(
    topology: Topology,
) -> dict[tuple[str, str], TopoLink]:
    """Index links by canonical (sorted) endpoint pair for O(1) hop lookup."""
    out: dict[tuple[str, str], TopoLink] = {}
    for link in topology.links:
        key = tuple(sorted((link.device_a, link.device_b)))
        # Multiple parallel links between the same pair: first wins (the
        # interface-level service_path only needs ONE representative
        # interface — the actual hashed flow lands on one of them).
        out.setdefault(key, link)  # type: ignore[arg-type]
    return out  # type: ignore[return-value]


def _interface_path_for(
    devices: tuple[str, ...],
    link_index: dict[tuple[str, str], TopoLink],
) -> tuple[str, ...]:
    """Derive `{hostname}:{interface}` tokens for each hop in `devices`.

    For a path `[A, B, C]`, returns
    `(A:if_A↔B, B:if_B↔A, B:if_B↔C, C:if_C↔B)`. Returns `()` if any
    hop is missing a link (rare; e.g. customer-edge stub).
    """
    if len(devices) < 2:
        return ()
    tokens: list[str] = []
    for prev, curr in zip(devices, devices[1:], strict=False):
        key = tuple(sorted((prev, curr)))
        link = link_index.get(key)  # type: ignore[arg-type]
        if link is None:
            return ()
        # Determine which endpoint of the link is prev vs curr.
        if link.device_a == prev:
            iface_prev = link.local_interface_a
            iface_curr = link.local_interface_b
        else:
            iface_prev = link.local_interface_b
            iface_curr = link.local_interface_a
        tokens.append(f"{prev}:{iface_prev}")
        tokens.append(f"{curr}:{iface_curr}")
    return tuple(tokens)


def _services_for(
    customer: Customer,
    topology: Topology,
    graph: nx.Graph[str],
    rng: random.Random,
    link_index: dict[tuple[str, str], TopoLink],
) -> list[Service]:
    if customer.contract_state not in ("active", "trial"):
        return []
    count_table = SERVICES_PER_TIER[customer.sla_tier]
    n_services = _weighted_choice(rng, count_table)
    services: list[Service] = []
    for i in range(n_services):
        svc_type = _weighted_choice(rng, SERVICE_TYPE_WEIGHTS)
        # Enterprise-only slice type rejected for bronze
        retries = 0
        while svc_type in ENTERPRISE_ONLY and customer.sla_tier == "bronze" and retries < 4:
            svc_type = _weighted_choice(rng, SERVICE_TYPE_WEIGHTS)
            retries += 1
        if svc_type in ENTERPRISE_ONLY and customer.sla_tier == "bronze":
            svc_type = "Broadband"   # fallback
        bw = _sample_bandwidth(svc_type, rng)
        ingress, egress = _pick_ingress_egress(customer, topology, rng)
        primary, backup = disjoint_pair(graph, ingress, egress)
        if not primary.devices:
            continue
        # A5 fold-in (2026-06-01) — taxonomy class + sensitivity profile.
        svc_class = service_type_to_class(svc_type)
        sensitivity = sensitivity_profile_for(svc_class)
        # A6 fold-in — interface-level path alongside primary_path.
        svc_path = _interface_path_for(primary.devices, link_index)
        services.append(
            Service(
                id=_service_id(customer.id, i),
                customer_id=customer.id,
                service_type=svc_type,
                bandwidth_gbps=bw,
                sla_target_avail=SLA_AVAIL_TARGET[customer.sla_tier],
                sla_target_latency_ms=LATENCY_TARGET_MS[svc_type],
                current_sla_state="healthy",
                primary_path=primary.devices,
                backup_path=backup.devices if backup else None,
                ingress_device=ingress,
                egress_device=egress,
                service_class=svc_class,
                sensitivity_profile=sensitivity,
                service_path=svc_path,
            )
        )
    return services


def generate_bss(seed: int, topology: Topology, plan: IpBgpPlan,
                 target_customers: int = TARGET_CUSTOMERS) -> BssBundle:
    """Deterministic BSS generation. Returns immutable BssBundle."""
    rng = random.Random(seed ^ 0xB55_DEEDC0DE)
    graph = build_graph(topology.links)
    customers: list[Customer] = []
    used_names: set[str] = set()
    while len(customers) < target_customers:
        c = _build_customer(rng, len(customers))
        # Collision handling
        if c.name in used_names:
            for attempt in range(2, 10):
                candidate_name = f"{c.name} #{attempt}"
                if candidate_name not in used_names:
                    c = Customer(
                        id=c.id, name=candidate_name, region=c.region,
                        country=c.country, language=c.language,
                        sla_tier=c.sla_tier, contact_methods=c.contact_methods,
                        contract_state=c.contract_state, current_nps=c.current_nps,
                        contract_monthly_eur=c.contract_monthly_eur,
                        metadata=c.metadata,
                    )
                    break
        used_names.add(c.name)
        customers.append(c)

    customers.sort(key=lambda c: c.id)
    link_index = _build_link_index(topology)
    services: list[Service] = []
    for c in customers:
        services.extend(_services_for(c, topology, graph, rng, link_index))

    # SDWAN_EDGE one per branch — every active/trial customer gets one virtual
    # branch edge, hostname EDGE-<cust_id_suffix>.
    sdwan_edges: list[str] = []
    for c in customers:
        if c.contract_state in ("active", "trial"):
            sdwan_edges.append(f"EDGE-{c.id.split('_', 1)[1]}")

    return BssBundle(
        customers=tuple(customers),
        services=tuple(services),
        sdwan_edges=tuple(sdwan_edges),
        customers_by_id={c.id: c for c in customers},
        services_by_id={s.id: s for s in services},
    )


# Re-export for callers that want one import.
_ = sites_by_region

__all__ = ["BssBundle", "TARGET_CUSTOMERS", "generate_bss"]
