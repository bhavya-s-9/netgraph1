"""Pydantic models for TMF Forum API shapes.

Per `docs_netgraph/04-data_model.md` + the relevant TMF Forum
specifications. Full envelopes — fields we don't populate in v1 are
optional/None so future implementations can fill them without breaking
clients.

- TMF-642 Alarm (Iter 3) — `TMF642Alarm`
- TMF-639 Resource Inventory (Iter 4) — `TMF639Resource`
- TMF-638 Service Inventory (Iter 4) — `TMF638Service`
- TMF-629 Customer Inventory (Iter 4) — `TMF629Customer`
- TMF-676 Trouble Ticket (Iter 4) — `TMF676TroubleTicket`
- TMF-640 Service Activation (Iter 5) — placeholder

All TMF envelopes inherit from `TMFBaseEntity` which carries the
`@type` / `@baseType` / `@schemaLocation` / `href` discriminators and
allows extra fields (`ConfigDict(extra="allow")`) per TMF guidance.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

# ─── Shared enums + envelope ────────────────────────────────────────

TMFSeverity = Literal["critical", "major", "minor", "warning", "indeterminate", "cleared"]
PerceivedSeverity = Literal["critical", "high", "medium", "low"]
SLATier = Literal["gold", "silver", "bronze"]


class TMFBaseEntity(BaseModel):
    """Common header shared by TMF resources."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    type_: str | None = Field(default=None, alias="@type")
    base_type: str | None = Field(default=None, alias="@baseType")
    schema_location: str | None = Field(default=None, alias="@schemaLocation")
    href: str | None = None


class RelatedParty(TMFBaseEntity):
    """Generic relatedParty reference. Used by tickets, services, alarms."""

    id: str
    name: str | None = None
    role: str | None = None
    referred_type: str | None = Field(default=None, alias="@referredType")


# ─── TMF-642 Alarm ──────────────────────────────────────────────────


class TMF642Alarm(TMFBaseEntity):
    """TMF-642 Alarm envelope."""

    id: str = Field(alias="alarmId")
    alarm_type: str = Field(alias="alarmType")
    alarmed_object_type: str | None = Field(default=None, alias="alarmedObjectType")
    alarmed_object: dict[str, Any] | None = Field(default=None, alias="alarmedObject")
    perceived_severity: TMFSeverity = Field(alias="perceivedSeverity")
    probable_cause: str | None = Field(default=None, alias="probableCause")
    specific_problem: str = Field(alias="specificProblem")
    alarm_reporting_time: datetime = Field(alias="alarmReportingTime")
    ack_state: Literal["acknowledged", "unacknowledged"] = Field(
        default="unacknowledged", alias="ackState"
    )
    ack_user_id: str | None = Field(default=None, alias="ackUserId")
    ack_system_id: str | None = Field(default=None, alias="ackSystemId")
    state_change_definition: list[dict[str, Any]] | None = Field(
        default=None, alias="stateChangeDefinition"
    )
    source_system_id: str | None = Field(default=None, alias="sourceSystemId")


# ─── TMF-639 Resource Inventory ─────────────────────────────────────


class ResourceCharacteristic(BaseModel):
    """One key-value characteristic of a Resource."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    name: str
    value: Any
    value_type: str | None = Field(default=None, alias="valueType")


class ResourcePlace(BaseModel):
    """Site reference within a Resource."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str | None = None
    name: str | None = None
    referred_type: str | None = Field(default="GeographicSite", alias="@referredType")


class TMF639Resource(TMFBaseEntity):
    """TMF-639 Resource Inventory v4."""

    id: str
    name: str
    description: str | None = None
    category: str | None = None
    administrative_state: Literal["locked", "unlocked", "shuttingDown"] = Field(
        default="unlocked", alias="administrativeState"
    )
    operational_state: Literal["enable", "disable"] = Field(
        default="enable", alias="operationalState"
    )
    resource_status: Literal[
        "standby", "alarm", "available", "reserved", "unknown", "suspended"
    ] = Field(default="available", alias="resourceStatus")
    usage_state: Literal["idle", "active", "busy"] = Field(
        default="idle", alias="usageState"
    )
    resource_version: str | None = Field(default=None, alias="resourceVersion")
    note: list[str] | None = None
    place: ResourcePlace | None = None
    resource_characteristic: list[ResourceCharacteristic] = Field(
        default_factory=list, alias="resourceCharacteristic"
    )
    related_party: list[RelatedParty] = Field(
        default_factory=list, alias="relatedParty"
    )
    valid_for_start: datetime | None = Field(default=None, alias="validForStartDateTime")


# ─── TMF-638 Service Inventory ──────────────────────────────────────


class ServiceCharacteristic(BaseModel):
    """One key-value characteristic of a Service."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    name: str
    value: Any
    value_type: str | None = Field(default=None, alias="valueType")


class ServiceSpecificationRef(BaseModel):
    """Pointer to the Service spec the service instance was built from."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str | None = None
    name: str | None = None
    version: str | None = None
    referred_type: str | None = Field(
        default="ServiceSpecification", alias="@referredType"
    )


class TMF638Service(TMFBaseEntity):
    """TMF-638 Service Inventory v4."""

    id: str
    name: str
    description: str | None = None
    category: str | None = None
    service_type: str | None = Field(default=None, alias="serviceType")
    # TMF-638 v4 states. "cancelled" is not in the spec — use "terminated".
    state: Literal[
        "feasibilityChecked", "designed", "reserved", "inactive", "active",
        "terminated"
    ] = "active"
    is_service_enabled: bool = Field(default=True, alias="isServiceEnabled")
    is_stateful: bool = Field(default=True, alias="isStateful")
    has_started: bool = Field(default=True, alias="hasStarted")
    start_date: datetime | None = Field(default=None, alias="startDate")
    end_date: datetime | None = Field(default=None, alias="endDate")
    service_characteristic: list[ServiceCharacteristic] = Field(
        default_factory=list, alias="serviceCharacteristic"
    )
    service_specification: ServiceSpecificationRef | None = Field(
        default=None, alias="serviceSpecification"
    )
    related_party: list[RelatedParty] = Field(
        default_factory=list, alias="relatedParty"
    )
    supporting_resource: list[dict[str, Any]] = Field(
        default_factory=list, alias="supportingResource"
    )


# ─── TMF-629 Customer Inventory ─────────────────────────────────────


class ContactMedium(BaseModel):
    """Customer contact channel (email/sms/voice)."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    medium_type: Literal["email", "phone", "sms", "voice"] = Field(alias="mediumType")
    preferred: bool = False
    characteristic: dict[str, Any] = Field(default_factory=dict)


class TMF629Customer(TMFBaseEntity):
    """TMF-629 Customer Management v4."""

    id: str
    name: str
    status: Literal["active", "suspended", "terminated"] = "active"
    valid_for_start: datetime | None = Field(default=None, alias="validForStartDateTime")
    contact_medium: list[ContactMedium] = Field(
        default_factory=list, alias="contactMedium"
    )
    related_party: list[RelatedParty] = Field(
        default_factory=list, alias="relatedParty"
    )
    payment_method: list[dict[str, Any]] = Field(
        default_factory=list, alias="paymentMethod"
    )
    characteristic: dict[str, Any] = Field(default_factory=dict)


# ─── TMF-676 Trouble Ticket ─────────────────────────────────────────


TicketStatus = Literal[
    "open", "in_progress", "resolved", "closed", "escalated", "cancelled"
]


class RelatedEntity(BaseModel):
    """Reference to a Situation or other entity tied to a ticket."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str
    name: str | None = None
    referred_type: str | None = Field(default=None, alias="@referredType")


class TMF676TroubleTicket(TMFBaseEntity):
    """TMF-676 Trouble Ticket v4."""

    id: str
    name: str
    description: str | None = None
    severity: PerceivedSeverity = "medium"
    priority: str | None = None
    status: TicketStatus = "open"
    status_change_reason: str | None = Field(default=None, alias="statusChangeReason")
    creation_date: datetime = Field(alias="creationDate")
    last_update: datetime | None = Field(default=None, alias="lastUpdate")
    resolution_date: datetime | None = Field(default=None, alias="resolutionDate")
    related_party: list[RelatedParty] = Field(
        default_factory=list, alias="relatedParty"
    )
    related_entity: list[RelatedEntity] = Field(
        default_factory=list, alias="relatedEntity"
    )
    note: list[str] = Field(default_factory=list)


__all__ = [
    "ContactMedium",
    "PerceivedSeverity",
    "RelatedEntity",
    "RelatedParty",
    "ResourceCharacteristic",
    "ResourcePlace",
    "SLATier",
    "ServiceCharacteristic",
    "ServiceSpecificationRef",
    "TMF629Customer",
    "TMF638Service",
    "TMF639Resource",
    "TMF642Alarm",
    "TMF676TroubleTicket",
    "TMFBaseEntity",
    "TMFSeverity",
    "TicketStatus",
]
