"""Juniper Junos vendor templates — `commit confirmed` pattern preserved."""

from __future__ import annotations

from typing import Any


def render(op: dict[str, Any], hostname: str, interface: str | None) -> list[str]:  # noqa: PLR0911
    verb = str(op.get("op", ""))
    if verb == "reserve_capacity":
        gbps = op.get("gbps", 0)
        sc = op.get("service_class", "best_effort")
        return [
            "configure exclusive",
            f"/* intent reserve_capacity {gbps:.1f}G class={sc} */",
            "commit confirmed 3",
        ]
    if verb == "delta_reserve_capacity":
        delta = float(op.get("gbps_delta", 0))
        sc = op.get("service_class", "best_effort")
        sign = "+" if delta >= 0 else ""
        return [
            "configure exclusive",
            f"/* intent delta_reserve_capacity {sign}{delta:.1f}G class={sc} */",
            "commit confirmed 3",
        ]
    if verb == "release_capacity":
        gbps = op.get("gbps", 0)
        sc = op.get("service_class", "best_effort")
        return [
            "configure exclusive",
            f"/* intent release_capacity {gbps:.1f}G class={sc} */",
            "commit confirmed 3",
        ]
    if verb == "migrate_service_path":
        return [
            "configure exclusive",
            "/* intent migrate_service_path (set protocols mpls lsp ...) */",
            "commit confirmed 3",
        ]
    if verb in ("install_backup_path", "remove_backup_path"):
        action = "set" if verb == "install_backup_path" else "delete"
        return [
            "configure exclusive",
            f"/* intent {verb} */",
            f"{action} protocols mpls lsp backup-policy",
            "commit confirmed 3",
        ]
    if verb == "set_interface_admin_state":
        state = op.get("state", "up")
        iface = interface or op.get("interface", "")
        change = "set" if state == "up" else "set"
        suffix = "delete disable" if state == "up" else "set disable"
        return [
            "configure exclusive",
            f"{change} interfaces {iface} {suffix}",
            "commit confirmed 3",
        ]
    if verb == "apply_qos_policy":
        iface = interface or op.get("interface", "")
        policy = op.get("policy_name", "")
        return [
            "configure exclusive",
            f"set class-of-service interfaces {iface} scheduler-map {policy}",
            "commit confirmed 3",
        ]
    return []
