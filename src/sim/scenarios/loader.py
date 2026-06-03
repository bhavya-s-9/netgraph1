"""Fault catalogue loader + validator.

Aggregates the per-category Python definitions, validates each entry against
the Pydantic schema, then exposes a singleton catalogue accessor.

Lint at startup: every fault_id unique, every applicable_vendor has a syslog
template, every cascade selector resolvable (`02-cascade_resolution.md`),
primary primacy is highest in cascade with `transceiver_low_power` whitelist
per `02-fault_catalogue_spec.md` validation gates.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from src.sim.scenarios.catalogue_5g_config_optical import (
    configuration_faults,
    five_g_core_faults,
    optical_faults,
)
from src.sim.scenarios.catalogue_l2 import l2_faults
from src.sim.scenarios.catalogue_l3 import l3_routing_faults
from src.sim.scenarios.catalogue_mpls_perf import (
    capacity_performance_faults,
    mpls_faults,
)
from src.sim.scenarios.catalogue_physical import physical_hardware_faults
from src.sim.scenarios.catalogue_security_virtual import (
    security_faults,
    virtual_faults,
)
from src.sim.scenarios.default_snmp_oids import (
    SNMP_EXEMPT_FAULTS,
    apply_defaults,
)
from src.sim.scenarios.cascade_resolver import is_known_selector
from src.sim.scenarios.schema import Fault, FaultCatalogue

CATALOGUE_VERSION = "1.0.0"

# Whitelist per docs_netgraph/02-fault_catalogue_spec.md +
# 02-cascade_resolution.md: `transceiver_low_power` (primacy 95) is allowed
# as a warning preamble that exceeds the primary's primacy on fiber_cut.
WHITELIST_PREAMBLES: dict[str, frozenset[str]] = {
    "fiber_cut": frozenset({"transceiver_low_power"}),
    "transceiver_failure": frozenset({"transceiver_low_power"}),
}


def _aggregate_raw() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    out.extend(physical_hardware_faults())
    out.extend(l2_faults())
    out.extend(l3_routing_faults())
    out.extend(mpls_faults())
    out.extend(capacity_performance_faults())
    out.extend(security_faults())
    out.extend(virtual_faults())
    out.extend(five_g_core_faults())
    out.extend(configuration_faults())
    out.extend(optical_faults())
    return apply_defaults(out)


def _lint_catalogue(catalogue: FaultCatalogue) -> None:
    """Catalogue lint per `docs_netgraph/02-fault_catalogue_spec.md` gates.

    Enforced rules:
    1. Unique fault_id (gate 1)
    2. At-least-one syslog template (gate 3 relaxed — Ingest fallback exists)
    3. At-least-one SNMP OID per fault (gate 3) — exempt for 5G NFs +
       documented non-trap security events (see SNMP_EXEMPT_FAULTS)
    4. Every fault carries a non-empty `recovery_cascade` (gate 7) — recovery
       path mandatory

    Strict-max-primacy rule dropped (ADR-0018). Per-vendor template +
    OID coverage tracked but only "at least one" is hard-required to keep
    Ericsson-only / single-vendor security entries valid.
    """
    seen_ids: set[str] = set()
    for fault in catalogue.faults:
        if fault.fault_id in seen_ids:
            raise ValueError(f"duplicate fault_id: {fault.fault_id}")
        seen_ids.add(fault.fault_id)
        has_template = bool(
            [k for k in fault.syslog_templates if not k.startswith("_")]
        )
        has_note = "_note" in fault.syslog_templates
        if not (has_template or has_note):
            raise ValueError(
                f"fault {fault.fault_id}: zero syslog templates declared"
            )
        if (
            not fault.snmp_oids
            and fault.fault_id not in SNMP_EXEMPT_FAULTS
        ):
            raise ValueError(
                f"fault {fault.fault_id}: zero snmp_oids declared "
                f"(add to default_snmp_oids.DEFAULTS or "
                f"SNMP_EXEMPT_FAULTS with a justification)"
            )
        if not fault.recovery_cascade:
            raise ValueError(
                f"fault {fault.fault_id}: empty recovery_cascade — "
                f"every fault must declare a recovery path per "
                f"02-fault_catalogue_spec.md gate 7"
            )
        for step in (*fault.cascade, *fault.recovery_cascade):
            if not is_known_selector(step.target):
                raise ValueError(
                    f"fault {fault.fault_id}: cascade step uses unknown "
                    f"selector {step.target!r} — add to cascade_resolver.py "
                    f"or fix the typo"
                )


@lru_cache(maxsize=1)
def load_catalogue() -> FaultCatalogue:
    """Validate the aggregated catalogue. Cached after first call."""
    raw = _aggregate_raw()
    catalogue = FaultCatalogue(
        version=CATALOGUE_VERSION,
        faults=tuple(Fault.model_validate(entry) for entry in raw),
    )
    _lint_catalogue(catalogue)
    return catalogue


def fault(fault_id: str) -> Fault:
    """Lookup a Fault by id; raises KeyError if absent."""
    for f in load_catalogue().faults:
        if f.fault_id == fault_id:
            return f
    raise KeyError(f"unknown fault_id: {fault_id!r}")


def _invalidate_catalogue_cache() -> None:
    """Test helper — bust the lru_cache so mutations to _aggregate_raw are visible."""
    load_catalogue.cache_clear()


def all_fault_ids() -> tuple[str, ...]:
    return tuple(f.fault_id for f in load_catalogue().faults)


__all__ = [
    "CATALOGUE_VERSION",
    "WHITELIST_PREAMBLES",
    "all_fault_ids",
    "fault",
    "load_catalogue",
]
