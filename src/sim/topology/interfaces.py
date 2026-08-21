"""Vendor- and speed-correct interface naming.

v2 critique fix: previous module returned 1G / 10G names for what should be
100G backbone interfaces. Real OBS backbone PE runs at 100GbE.

Conventions:
- Cisco IOS-XR / IOS-XE:
    1G    GigabitEthernet0/0/1
    10G   TenGigE0/0/0/1
    100G  HundredGigE0/0/0/1
    400G  FourHundredGigE0/0/0/1
- Juniper Junos:
    1G    ge-0/0/1
    10G   xe-0/0/1
    100G  et-0/0/1
    400G  et-0/0/1     (et- covers 40G/100G/400G)
- Nokia SR-OS: speed-agnostic 1/1/1 etc.
- Palo Alto / Fortinet firewall: ethernet1/1, port1
- Ciena Waveserver: 1-1-1 (chassis-slot-port)
"""

from __future__ import annotations

from typing import Literal

from src.sim.topology.roles import VendorId

Speed = Literal["1G", "10G", "100G", "400G"]


def interface_name(
    vendor: VendorId, slot: int, port: int, speed: Speed = "10G", sub: int = 0
) -> str:
    if vendor == "cisco_iosxr":
        if speed == "1G":
            return f"GigabitEthernet0/0/{slot}/{port}"
        if speed == "10G":
            return f"TenGigE0/0/{slot}/{port}"
        if speed == "100G":
            return f"HundredGigE0/0/{slot}/{port}"
        if speed == "400G":
            return f"FourHundredGigE0/0/{slot}/{port}"
    if vendor == "cisco_iosxe":
        if speed == "1G":
            return f"GigabitEthernet0/{slot}/{port}"
        if speed == "10G":
            return f"TenGigE0/{slot}/{port}"
        if speed == "100G":
            return f"HundredGigE0/{slot}/{port}"
        if speed == "400G":
            return f"FourHundredGigE0/{slot}/{port}"
    if vendor == "nokia_sros":
        return f"{slot + 1}/{port // 8 + 1}/{(port % 8) + 1}"
    if vendor == "juniper_junos":
        if speed == "1G":
            return f"ge-0/{slot}/{port}"
        if speed == "10G":
            return f"xe-0/{slot}/{port}"
        if speed in ("100G", "400G"):
            return f"et-0/{slot}/{port}"
    if vendor in {"palo_alto", "fortinet"}:
        return f"ethernet1/{port + 1}"
    if vendor == "ciena_waveserver":
        return f"{slot + 1}-{(port // 16) + 1}-{(port % 16) + 1}"
    if vendor in {"arbor", "thousandeyes"}:
        return f"eth{port}"
    if vendor == "cisco_meraki":
        return f"wan{port + 1}" if port < 2 else f"lan{port - 1}"
    if vendor == "cisco_cedge":
        return f"GigabitEthernet{slot}/{port}"
    raise ValueError(f"unknown vendor: {vendor!r}")


def link_speed_for_type(link_type: str) -> Speed:
    """Default Ethernet speed by link type."""
    if link_type in {"backbone", "metro", "ibgp_rr", "optical", "dcfabric"}:
        return "100G"
    if link_type in {"aggregation", "fw_attach"}:
        return "10G"
    if link_type in {"service", "sdwan_overlay", "local_loop", "carrier_ethernet"}:
        return "10G"
    return "1G"


__all__ = ["Speed", "interface_name", "link_speed_for_type"]
