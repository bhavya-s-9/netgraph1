"""Customer + Service dataclasses for the BSS simulator.

Field shapes follow `docs_netgraph/01-bss_generator.md` Customer record
schema + service distribution tables. Pydantic envelopes for TMF-629 /
TMF-638 responses land in Iter 4 (Twin) — these are the runtime in-memory
shapes used by the simulator.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

SlaTier = Literal["gold", "silver", "bronze"]
ContractState = Literal["active", "suspended", "trial", "churned"]
Region = Literal["EMEA", "Americas", "APAC"]
Language = Literal["en", "fr", "de", "es", "ja", "zh", "pt"]
ContactMethod = Literal["sms", "email", "voice"]
ServiceType = Literal[
    "MPLS_L3VPN", "MPLS_L2VPN", "Broadband", "DIA",
    "IPsec_VPN", "5G_eMBB", "5G_URLLC", "5G_mMTC",
]
SlaState = Literal["healthy", "degraded", "breached"]


@dataclass(slots=True)
class Customer:
    """One BSS customer record."""

    id: str
    name: str
    region: Region
    country: str               # ISO-3166 alpha-2
    language: Language
    sla_tier: SlaTier
    contact_methods: tuple[ContactMethod, ...]
    contract_state: ContractState
    current_nps: int           # -100..+100
    contract_monthly_eur: float
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(slots=True)
class Service:
    """One service attached to a Customer.

    A5 fields (`service_class`, `sensitivity_profile`) and A6 field
    (`service_path` — interface-level hops alongside the existing
    hostname-level `primary_path`) added 2026-06-01 per
    `docs_netgraph/00-iteration_status.md` Iter 6 NetoAI-parity
    cheap fold-ins.
    """

    id: str
    customer_id: str
    service_type: ServiceType
    bandwidth_gbps: float
    sla_target_avail: float    # e.g. 0.9999 for gold
    sla_target_latency_ms: float | None
    current_sla_state: SlaState
    primary_path: tuple[str, ...]    # ordered device hostnames
    backup_path: tuple[str, ...] | None
    ingress_device: str
    egress_device: str
    # A5 — taxonomy + per-class QoS thresholds (RFC 4594 / 3GPP TS 23.501
    # / ITU-T Y.1541 cited in `docs_netgraph/01-service_classes.md`).
    service_class: str | None = None
    sensitivity_profile: dict[str, object] | None = None
    # A6 — interface-level path: "{hostname}:{interface}" tokens, one
    # per hop endpoint. Empty if topology lacks link data for the path.
    service_path: tuple[str, ...] = ()
    metadata: dict[str, object] = field(default_factory=dict)


__all__ = [
    "ContactMethod",
    "ContractState",
    "Customer",
    "Language",
    "Region",
    "Service",
    "ServiceType",
    "SlaState",
    "SlaTier",
]
