"""Nokia SR-OS (MD-CLI) vendor templates."""

from __future__ import annotations

from typing import Any


def render(op: dict[str, Any], hostname: str, interface: str | None) -> list[str]:  # noqa: PLR0911
    verb = str(op.get("op", ""))
    if verb == "reserve_capacity":
        gbps = op.get("gbps", 0)
        sc = op.get("service_class", "best_effort")
        return [
            "edit-config exclusive",
            f"# intent reserve_capacity {gbps:.1f}G class={sc}",
            "commit",
        ]
    if verb == "delta_reserve_capacity":
        delta = float(op.get("gbps_delta", 0))
        sc = op.get("service_class", "best_effort")
        sign = "+" if delta >= 0 else ""
        return [
            "edit-config exclusive",
            f"# intent delta_reserve_capacity {sign}{delta:.1f}G class={sc}",
            "commit",
        ]
    if verb == "release_capacity":
        gbps = op.get("gbps", 0)
        sc = op.get("service_class", "best_effort")
        return [
            "edit-config exclusive",
            f"# intent release_capacity {gbps:.1f}G class={sc}",
            "commit",
        ]
    if verb == "migrate_service_path":
        return [
            "edit-config exclusive",
            "# intent migrate_service_path (configure router mpls lsp ...)",
            "commit",
        ]
    if verb in ("install_backup_path", "remove_backup_path"):
        action = "configure" if verb == "install_backup_path" else "delete"
        return [
            "edit-config exclusive",
            f"# intent {verb}",
            f"{action} router mpls lsp backup",
            "commit",
        ]
    if verb == "set_interface_admin_state":
        state = op.get("state", "up")
        iface = interface or op.get("interface", "")
        admin = "no shutdown" if state == "up" else "shutdown"
        return [
            "edit-config exclusive",
            f"configure port {iface} {admin}",
            "commit",
        ]
    if verb == "apply_qos_policy":
        iface = interface or op.get("interface", "")
        policy = op.get("policy_name", "")
        return [
            "edit-config exclusive",
            f"configure port {iface} egress sap-egress {policy}",
            "commit",
        ]
    return []
