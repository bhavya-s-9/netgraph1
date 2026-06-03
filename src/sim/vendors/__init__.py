"""Per-vendor behaviour modules.

Per `docs_netgraph/01-vendor_specs.md` six vendors are modelled. Each module
exposes a `VendorModel` instance carrying:
- Allowed OS versions + weighted distribution
- Syslog header builder + parser regex (or None for Ericsson Prometheus path)
- Command-grammar regex map for the sim grader
- Counter set declared by this vendor (joins universal + role-specific)
- SNMP OID map keyed by canonical alarm type → trap OID

Public accessor: `get_vendor_model(VendorId) -> VendorModel`.
"""

from __future__ import annotations

from src.sim.topology.roles import VendorId
from src.sim.vendors.base import VendorModel
from src.sim.vendors.cisco_iosxe import MODEL as _CISCO_IOSXE
from src.sim.vendors.cisco_iosxr import MODEL as _CISCO_IOSXR
from src.sim.vendors.ericsson import MODEL as _ERICSSON
from src.sim.vendors.huawei_vrp import MODEL as _HUAWEI_VRP
from src.sim.vendors.juniper_junos import MODEL as _JUNIPER_JUNOS
from src.sim.vendors.nokia_sros import MODEL as _NOKIA_SROS

_REGISTRY: dict[VendorId, VendorModel] = {
    "cisco_iosxe": _CISCO_IOSXE,
    "cisco_iosxr": _CISCO_IOSXR,
    "nokia_sros": _NOKIA_SROS,
    "juniper_junos": _JUNIPER_JUNOS,
    "huawei_vrp": _HUAWEI_VRP,
    "ericsson": _ERICSSON,
}


def get_vendor_model(vendor: VendorId) -> VendorModel:
    """Return the VendorModel for the given vendor id."""
    try:
        return _REGISTRY[vendor]
    except KeyError as e:
        raise KeyError(f"unknown vendor id: {vendor!r}") from e


_ORDER: tuple[VendorId, ...] = (
    "cisco_iosxe", "cisco_iosxr", "nokia_sros",
    "juniper_junos", "huawei_vrp", "ericsson",
)


def all_vendor_models() -> tuple[VendorModel, ...]:
    """Stable-ordered tuple of all six vendor models."""
    return tuple(_REGISTRY[v] for v in _ORDER)


__all__ = ["VendorModel", "all_vendor_models", "get_vendor_model"]
