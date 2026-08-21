"""Vendor → renderer mapping. Adding a vendor = adding a row here."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from src.napi.write.renderer import (
    cisco_iosxe,
    cisco_iosxr,
    juniper_junos,
    nokia_sros,
)

VendorRenderer = Callable[[dict[str, Any], str, str | None], list[str]]

# `cisco_iosxe` is intentionally a loud stub — IOS-XE grammar differs from
# IOS-XR and v2 only ships IOS-XR templates. Better to fail loud than push
# wrong CLI silently. v3 supplies the real IOS-XE templates and unmaps.
VENDOR_RENDERERS: dict[str, VendorRenderer] = {
    "cisco_iosxr": cisco_iosxr.render,
    "cisco_iosxe": cisco_iosxe.render,
    "juniper_junos": juniper_junos.render,
    "juniper": juniper_junos.render,
    "nokia_sros": nokia_sros.render,
    "nokia": nokia_sros.render,
}


def known_vendors() -> tuple[str, ...]:
    return tuple(sorted(VENDOR_RENDERERS))
