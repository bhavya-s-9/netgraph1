"""Build intent JSON + rollback intent for NAPI-Write (Phase 4 will consume).

The intent JSON is the structured spec that Phase 4 turns into vendor configs
via NSO. Rollback intent is the inverse — what to push if the change goes
wrong, so the operator can revert without re-deriving it.

v2 emits the JSON shapes; v3 NAPI-Write reads them and renders per-vendor.
"""

from __future__ import annotations

import uuid
from typing import Any

from src.agents.postsales.change_options import ChangeOption
from src.agents.postsales.service_lookup import ServiceRecord


def _intent_id() -> str:
    return f"intent-{uuid.uuid4().hex[:12]}"


def build_intent(
    service: ServiceRecord, option: ChangeOption
) -> dict[str, Any]:
    """Forward intent — apply the change."""
    intent_id = _intent_id()
    base: dict[str, Any] = {
        "intent_id": intent_id,
        "intent_kind": option.kind,
        "service_id": service.id,
        "customer_id": service.customer_id,
        "endpoint_a_pop": service.endpoint_a_pop,
        "endpoint_b_pop": service.endpoint_b_pop,
        "service_class": service.service_class,
        "current_bandwidth_gbps": service.bandwidth_gbps,
        "target_bandwidth_gbps": (
            option.new_bandwidth_gbps
            if option.new_bandwidth_gbps is not None
            else service.bandwidth_gbps
        ),
        "current_path_link_ids": list(service.path_link_ids),
        "new_path_link_ids": list(option.new_path_link_ids),
        "backup_path_link_ids": list(option.backup_path_link_ids),
        "carriers_after": list(option.carriers_after),
        "operations": _operations_for(service, option),
    }
    return base


def build_rollback(
    service: ServiceRecord, option: ChangeOption
) -> dict[str, Any]:
    """Inverse intent — revert the change. Encodes restoring the pre-change
    path + bandwidth."""
    rollback_id = _intent_id()
    return {
        "intent_id": rollback_id,
        "intent_kind": f"rollback_{option.kind}",
        "service_id": service.id,
        "customer_id": service.customer_id,
        "endpoint_a_pop": service.endpoint_a_pop,
        "endpoint_b_pop": service.endpoint_b_pop,
        "restore_bandwidth_gbps": service.bandwidth_gbps,
        "restore_path_link_ids": list(service.path_link_ids),
        "drop_path_link_ids": list(option.new_path_link_ids),
        "drop_backup_path_link_ids": list(option.backup_path_link_ids),
        "operations": _operations_for_rollback(service, option),
    }


def _operations_for(service: ServiceRecord, option: ChangeOption) -> list[dict[str, Any]]:
    """A small ordered list of low-level operations Phase 4 will translate."""
    ops: list[dict[str, Any]] = []
    if option.kind == "bandwidth_upgrade":
        new_links = option.new_path_link_ids or service.path_link_ids
        target_bw = option.new_bandwidth_gbps
        if new_links == service.path_link_ids:
            # In-place upgrade — same links, just more bandwidth. Emit a
            # single delta op so capacity is never double-counted between
            # reserve and release (old + new on the same links would briefly
            # show as ~2x the booking).
            if target_bw is not None and target_bw != service.bandwidth_gbps:
                ops.append({"op": "delta_reserve_capacity",
                            "links": list(new_links),
                            "service_class": service.service_class,
                            "gbps_delta": target_bw - service.bandwidth_gbps})
        else:
            # True migration — reserve on new, swing, release on old. The
            # old path is disjoint from the new so the bookings don't stomp.
            if target_bw is not None:
                ops.append({"op": "reserve_capacity",
                            "links": list(new_links),
                            "service_class": service.service_class,
                            "gbps": target_bw})
            ops.append({"op": "migrate_service_path",
                        "from": list(service.path_link_ids),
                        "to": list(new_links)})
            ops.append({"op": "release_capacity",
                        "links": list(service.path_link_ids),
                        "service_class": service.service_class,
                        "gbps": service.bandwidth_gbps})
    elif option.kind == "bandwidth_downgrade":
        ops.append({"op": "release_capacity",
                    "links": list(service.path_link_ids),
                    "service_class": service.service_class,
                    "gbps": (service.bandwidth_gbps - (option.new_bandwidth_gbps or 0))})
    elif option.kind in ("path_swap", "carrier_migration"):
        ops.append({"op": "reserve_capacity",
                    "links": list(option.new_path_link_ids),
                    "service_class": service.service_class,
                    "gbps": service.bandwidth_gbps})
        ops.append({"op": "migrate_service_path",
                    "from": list(service.path_link_ids),
                    "to": list(option.new_path_link_ids)})
        ops.append({"op": "release_capacity",
                    "links": list(service.path_link_ids),
                    "service_class": service.service_class,
                    "gbps": service.bandwidth_gbps})
    elif option.kind == "add_diversity":
        ops.append({"op": "reserve_capacity",
                    "links": list(option.backup_path_link_ids),
                    "service_class": service.service_class,
                    "gbps": service.bandwidth_gbps})
        ops.append({"op": "install_backup_path",
                    "primary_links": list(option.new_path_link_ids or service.path_link_ids),
                    "backup_links": list(option.backup_path_link_ids)})
    return ops


def _operations_for_rollback(
    service: ServiceRecord, option: ChangeOption
) -> list[dict[str, Any]]:
    if option.kind == "bandwidth_upgrade":
        new_links = option.new_path_link_ids or service.path_link_ids
        target_bw = option.new_bandwidth_gbps
        if new_links == service.path_link_ids:
            # In-place upgrade rolls back by the same delta in reverse —
            # never emit `gbps: None` (Phase-4 NAPI-Write would choke).
            ops: list[dict[str, Any]] = []
            if target_bw is not None and target_bw != service.bandwidth_gbps:
                ops.append({"op": "delta_reserve_capacity",
                            "links": list(new_links),
                            "service_class": service.service_class,
                            "gbps_delta": service.bandwidth_gbps - target_bw})
            return ops
        ops = [
            {"op": "reserve_capacity",
             "links": list(service.path_link_ids),
             "service_class": service.service_class,
             "gbps": service.bandwidth_gbps},
            {"op": "migrate_service_path",
             "from": list(new_links),
             "to": list(service.path_link_ids)},
        ]
        if target_bw is not None:
            ops.append({"op": "release_capacity",
                        "links": list(new_links),
                        "service_class": service.service_class,
                        "gbps": target_bw})
        return ops
    if option.kind == "bandwidth_downgrade":
        return [
            {"op": "reserve_capacity",
             "links": list(service.path_link_ids),
             "service_class": service.service_class,
             "gbps": service.bandwidth_gbps - (option.new_bandwidth_gbps or 0)},
        ]
    if option.kind in ("path_swap", "carrier_migration"):
        return [
            {"op": "reserve_capacity",
             "links": list(service.path_link_ids),
             "service_class": service.service_class,
             "gbps": service.bandwidth_gbps},
            {"op": "migrate_service_path",
             "from": list(option.new_path_link_ids),
             "to": list(service.path_link_ids)},
            {"op": "release_capacity",
             "links": list(option.new_path_link_ids),
             "service_class": service.service_class,
             "gbps": service.bandwidth_gbps},
        ]
    if option.kind == "add_diversity":
        return [
            {"op": "remove_backup_path",
             "primary_links": list(option.new_path_link_ids or service.path_link_ids),
             "backup_links": list(option.backup_path_link_ids)},
            {"op": "release_capacity",
             "links": list(option.backup_path_link_ids),
             "service_class": service.service_class,
             "gbps": service.bandwidth_gbps},
        ]
    return []
