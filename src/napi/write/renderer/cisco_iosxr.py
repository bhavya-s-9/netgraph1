"""Cisco IOS-XR vendor templates.

Each function takes (op_dict, hostname, interface_or_none) and returns the
ordered CLI commands. Templates are intentionally minimal — v3 NSO renders
the canonical YANG; this is a sim-shaped approximation that's structurally
realistic for tests and demos.
"""

from __future__ import annotations

from typing import Any


def render(op: dict[str, Any], hostname: str, interface: str | None) -> list[str]:  # noqa: PLR0911
    verb = str(op.get("op", ""))
    if verb == "reserve_capacity":
        gbps = op.get("gbps", 0)
        sc = op.get("service_class", "best_effort")
        return [
            "configure exclusive",
            f"! intent reserve_capacity {gbps:.1f}G class={sc}",
            "commit confirmed 3-minute",
        ]
    if verb == "delta_reserve_capacity":
        delta = float(op.get("gbps_delta", 0))
        sc = op.get("service_class", "best_effort")
        sign = "+" if delta >= 0 else ""
        return [
            "configure exclusive",
            f"! intent delta_reserve_capacity {sign}{delta:.1f}G class={sc}",
            "commit confirmed 3-minute",
        ]
    if verb == "release_capacity":
        gbps = op.get("gbps", 0)
        sc = op.get("service_class", "best_effort")
        return [
            "configure exclusive",
            f"! intent release_capacity {gbps:.1f}G class={sc}",
            "commit confirmed 3-minute",
        ]
    if verb == "migrate_service_path":
        return [
            "configure exclusive",
            "! intent migrate_service_path (PE-level segment-routing policy update)",
            "commit confirmed 3-minute",
        ]
    if verb in ("install_backup_path", "remove_backup_path"):
        action = "set" if verb == "install_backup_path" else "no"
        return [
            "configure exclusive",
            f"! intent {verb}",
            f"{action} segment-routing traffic-eng policy backup",
            "commit confirmed 3-minute",
        ]
    if verb == "set_interface_admin_state":
        state = op.get("state", "up")
        iface = interface or op.get("interface", "")
        return [
            "configure exclusive",
            f"interface {iface}",
            "shutdown" if state == "down" else "no shutdown",
            "commit confirmed 3-minute",
        ]
    if verb == "apply_qos_policy":
        iface = interface or op.get("interface", "")
        policy = op.get("policy_name", "")
        return [
            "configure exclusive",
            f"interface {iface}",
            f"service-policy output {policy}",
            "commit confirmed 3-minute",
        ]
    return []
