"""Service-class taxonomy loader + mapping (A5 fold-in, 2026-06-01).

Reads `data/service_classes.yaml` (side chat A 2026-06-01) and exposes:

- `load_service_classes()` → loads + memoises the YAML
- `SERVICE_CLASSES` → tuple[str, ...] of valid class names
- `service_type_to_class(svc_type)` → maps sim-internal `ServiceType`
  enum → NetoAI-parity `service_class` enum
- `sensitivity_profile_for(class_name)` → flat dict of thresholds
  ready to write into the `services.sensitivity_profile` JSONB column

Per `docs_netgraph/01-service_classes.md`.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from src.sim.bss.models import ServiceType

# Canonical 7-class taxonomy (mirrors the CHECK constraint on
# `services.service_class` from migration 0003).
SERVICE_CLASSES: tuple[str, ...] = (
    "CDN",
    "5G_BACKHAUL",
    "MPLS_L3VPN",
    "INTERNET_TRANSIT",
    "IOT_TELEMETRY",
    "ENTERPRISE_DIA",
    "BROADCAST_VIDEO",
)

# Map sim ServiceType → A5 service_class. Justification:
#   MPLS_L3VPN / MPLS_L2VPN  → MPLS_L3VPN (L2VPN's QoS profile sits in the
#                              same DSCP class as L3VPN per RFC 4594 §4.6)
#   Broadband                → INTERNET_TRANSIT
#   DIA / IPsec_VPN          → ENTERPRISE_DIA (dedicated internet access)
#   5G_eMBB / 5G_URLLC       → 5G_BACKHAUL (both ride the N3 backhaul plane)
#   5G_mMTC                  → IOT_TELEMETRY (massive machine-type comms)
#
# CDN + BROADCAST_VIDEO are not currently auto-mapped — sim BSS has no
# explicit ServiceType for them. Future generator extensions adding
# "CDN_EGRESS" or "BROADCAST" service types should add the mapping here.
_TYPE_TO_CLASS: dict[ServiceType, str] = {
    "MPLS_L3VPN": "MPLS_L3VPN",
    "MPLS_L2VPN": "MPLS_L3VPN",
    "Broadband": "INTERNET_TRANSIT",
    "DIA": "ENTERPRISE_DIA",
    "IPsec_VPN": "ENTERPRISE_DIA",
    "5G_eMBB": "5G_BACKHAUL",
    "5G_URLLC": "5G_BACKHAUL",
    "5G_mMTC": "IOT_TELEMETRY",
}

_DATA_PATH = Path(__file__).resolve().parents[3] / "data" / "service_classes.yaml"


@lru_cache(maxsize=1)
def load_service_classes() -> dict[str, dict[str, Any]]:
    """Load `data/service_classes.yaml` once per process; return the
    `classes` mapping."""
    raw = yaml.safe_load(_DATA_PATH.read_text(encoding="utf-8"))
    classes = raw.get("classes")
    if not isinstance(classes, dict):
        raise RuntimeError(
            f"{_DATA_PATH} is malformed: missing or non-dict `classes` key"
        )
    missing = set(SERVICE_CLASSES) - set(classes)
    if missing:
        raise RuntimeError(
            f"{_DATA_PATH} missing required class entries: {sorted(missing)}"
        )
    return classes


def service_type_to_class(svc_type: ServiceType) -> str:
    """Map sim `ServiceType` → A5 `service_class`."""
    try:
        return _TYPE_TO_CLASS[svc_type]
    except KeyError as exc:
        raise KeyError(
            f"no service_class mapping for ServiceType {svc_type!r}; "
            "extend _TYPE_TO_CLASS in src/sim/bss/service_classes.py"
        ) from exc


def sensitivity_profile_for(class_name: str) -> dict[str, Any]:
    """Return the per-class sensitivity profile JSONB-ready dict.

    The shape is exactly what gets written into
    `services.sensitivity_profile` so the agent reads it back as-is
    without an extra YAML lookup at query time.
    """
    classes = load_service_classes()
    cls = classes.get(class_name)
    if cls is None:
        raise KeyError(f"unknown service_class: {class_name!r}")
    profile = cls.get("sensitivity_profile")
    if not isinstance(profile, dict):
        raise RuntimeError(
            f"service_class {class_name!r} missing sensitivity_profile"
        )
    return dict(profile)


__all__ = [
    "SERVICE_CLASSES",
    "load_service_classes",
    "sensitivity_profile_for",
    "service_type_to_class",
]
