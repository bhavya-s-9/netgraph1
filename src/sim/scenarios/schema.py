"""Pydantic schema for fault catalogue entries.

Mirrors `docs_netgraph/02-fault_catalogue_spec.md` JSON schema. Validation
runs at sim startup (`scripts/lint_fault_catalogue.py` + the loader). Any
mismatch refuses to start — fail-loud > fail-silent.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Category = Literal[
    "Physical", "Hardware", "L2", "L3 Routing", "MPLS",
    "Capacity", "Performance", "Security", "Virtual",
    "5G Core", "Configuration", "Optical",
]

Severity = Literal["critical", "high", "medium", "low"]
Urgency = Literal["immediate", "standard", "scheduled"]
AffectedLayer = Literal[
    "Physical", "L2", "L3", "MPLS", "5G",
    "Service", "Config", "Security", "Virtual", "Optical",
]
AgentFixable = Literal["yes", "no", "partial", "predictive"]
DurationModel = Literal["persistent", "self_recovering", "cascading"]

FAULT_ID_RE = re.compile(r"^[a-z][a-z0-9_]+$")
CVE_RE = re.compile(r"^CVE-[0-9]{4}-[0-9]+$")


class PrimaryAlarm(BaseModel):
    """Headline alarm fired immediately on injection."""

    model_config = ConfigDict(extra="forbid")

    type: str
    target: str
    primacy: int = Field(ge=0, le=100)
    detection: str | None = None


class CascadeStep(BaseModel):
    """One step of a fault cascade (or recovery cascade)."""

    model_config = ConfigDict(extra="allow")

    delay_ms: int = Field(ge=0)
    alarm: str
    target: str
    primacy: int = Field(ge=0, le=100)
    conditional: str | None = None
    multiplier: str | None = None


class SnmpOid(BaseModel):
    """Per-vendor SNMP OID + varbinds for one alarm type."""

    model_config = ConfigDict(extra="forbid")

    vendor: str
    oid: str = Field(pattern=r"^[0-9.]+$")
    varbinds: dict[str, object] = Field(default_factory=dict)


class Fault(BaseModel):
    """One fault catalogue entry."""

    model_config = ConfigDict(extra="allow")

    fault_id: str
    category: Category
    severity: Severity
    urgency: Urgency
    affected_layer: AffectedLayer
    applicable_roles: tuple[str, ...]
    applicable_vendors: tuple[str, ...]
    primary_alarm: PrimaryAlarm
    cascade: tuple[CascadeStep, ...] = ()
    recovery_cascade: tuple[CascadeStep, ...] = ()
    snmp_oids: tuple[SnmpOid, ...] = ()
    syslog_templates: dict[str, str] = Field(default_factory=dict)
    gnmi_paths: tuple[str, ...] = ()
    intent_for_resolution: str | None = None
    agent_fixable: AgentFixable = "no"
    duration_model: DurationModel = "persistent"
    self_recover_seconds: int | None = None
    cve_references: tuple[str, ...] = ()
    specification_refs: tuple[str, ...] = ()
    description: str = Field(min_length=20)

    @field_validator("fault_id")
    @classmethod
    def _fault_id_format(cls, v: str) -> str:
        if not FAULT_ID_RE.match(v):
            raise ValueError(f"bad fault_id: {v!r}")
        return v

    @field_validator("cve_references")
    @classmethod
    def _cve_format(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        for cve in v:
            if not CVE_RE.match(cve):
                raise ValueError(f"bad CVE ref: {cve!r}")
        return v

    @field_validator("applicable_vendors")
    @classmethod
    def _at_least_one_vendor(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        if not v:
            raise ValueError("at least one applicable_vendor required")
        return v


class FaultCatalogue(BaseModel):
    """The full catalogue document."""

    model_config = ConfigDict(extra="forbid")

    version: str
    faults: tuple[Fault, ...]


__all__ = [
    "AffectedLayer",
    "AgentFixable",
    "CascadeStep",
    "Category",
    "DurationModel",
    "Fault",
    "FaultCatalogue",
    "PrimaryAlarm",
    "Severity",
    "SnmpOid",
    "Urgency",
]
