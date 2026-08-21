"""Vendor renderer dispatch + per-vendor templates."""

from __future__ import annotations

import pytest

from src.napi.write.renderer import VENDOR_RENDERERS, render
from src.napi.write.renderer.base import RenderContext, affected_devices


def _ctx(devices_for_link: dict[str, list[tuple[str, str | None]]],
         vendor_for_host: dict[str, str]) -> RenderContext:
    return RenderContext(
        devices_for_link=lambda lid: devices_for_link.get(lid, []),
        vendor_for_host=lambda h: vendor_for_host.get(h, "cisco_iosxr"),
    )


def test_render_dispatches_per_device_vendor() -> None:
    ctx = _ctx(
        devices_for_link={"L-1": [("PE-A", "Eth0/0/0"), ("PE-B", "Eth0/0/1")]},
        vendor_for_host={"PE-A": "cisco_iosxr", "PE-B": "juniper_junos"},
    )
    intent = {
        "intent_id": "i1", "intent_kind": "bandwidth_upgrade",
        "service_id": "svc-1",
        "operations": [
            {"op": "delta_reserve_capacity", "links": ["L-1"],
             "service_class": "real_time", "gbps_delta": 5.0},
        ],
    }
    bundles = render(intent, context=ctx)
    assert len(bundles) == 2
    by_host = {b.hostname: b for b in bundles}
    assert by_host["PE-A"].vendor == "cisco_iosxr"
    assert "commit confirmed" in " ".join(by_host["PE-A"].commands)
    assert by_host["PE-B"].vendor == "juniper_junos"
    assert "commit confirmed" in " ".join(by_host["PE-B"].commands)


def test_render_preserves_op_order() -> None:
    ctx = _ctx(
        devices_for_link={"L-1": [("PE-A", "Eth0")], "L-2": [("PE-B", "Eth0")]},
        vendor_for_host={"PE-A": "cisco_iosxr", "PE-B": "cisco_iosxr"},
    )
    intent = {
        "intent_id": "i1", "intent_kind": "path_swap",
        "service_id": "svc-1",
        "operations": [
            {"op": "reserve_capacity", "links": ["L-1"],
             "service_class": "real_time", "gbps": 10.0},
            {"op": "migrate_service_path", "from": ["L-1"], "to": ["L-2"]},
            {"op": "release_capacity", "links": ["L-1"],
             "service_class": "real_time", "gbps": 10.0},
        ],
    }
    bundles = render(intent, context=ctx)
    # Op 0 bundles come first, op 2 last.
    op_idxs = [b.order_hint for b in bundles]
    assert op_idxs == sorted(op_idxs)


def test_render_handles_set_interface_admin_state() -> None:
    ctx = _ctx(devices_for_link={}, vendor_for_host={"PE-A": "cisco_iosxr"})
    intent = {
        "intent_id": "i1", "intent_kind": "bandwidth_upgrade",
        "service_id": "svc-1",
        "operations": [
            {"op": "set_interface_admin_state",
             "hostname": "PE-A", "interface": "HundredGigE0/0/0", "state": "down"},
        ],
    }
    bundles = render(intent, context=ctx)
    assert len(bundles) == 1
    assert "shutdown" in " ".join(bundles[0].commands)
    assert "HundredGigE0/0/0" in " ".join(bundles[0].commands)


def test_affected_devices_walks_every_link_set() -> None:
    ctx = _ctx(
        devices_for_link={
            "L-1": [("PE-A", "Eth0"), ("PE-B", "Eth0")],
            "L-2": [("PE-B", "Eth1"), ("PE-C", "Eth0")],
        },
        vendor_for_host={"PE-A": "cisco_iosxr", "PE-B": "juniper_junos",
                          "PE-C": "nokia_sros"},
    )
    intent = {
        "operations": [
            {"op": "reserve_capacity", "links": ["L-1"],
             "service_class": "real_time", "gbps": 5.0},
            {"op": "migrate_service_path", "from": ["L-1"], "to": ["L-2"]},
        ],
    }
    devs = affected_devices(intent, context=ctx)
    assert set(devs) == {"PE-A", "PE-B", "PE-C"}


def test_unknown_vendor_raises_rendering_error() -> None:
    from src.napi.write.renderer import RenderingError
    ctx = _ctx(
        devices_for_link={"L-1": [("X-1", "Eth0")]},
        vendor_for_host={"X-1": "mystery_os"},
    )
    intent = {
        "intent_id": "i1", "intent_kind": "bandwidth_upgrade",
        "service_id": "svc-1",
        "operations": [
            {"op": "reserve_capacity", "links": ["L-1"],
             "service_class": "real_time", "gbps": 5.0},
        ],
    }
    with pytest.raises(RenderingError):
        render(intent, context=ctx)


def test_all_known_vendors_render_all_postsales_verbs() -> None:
    """Each implemented vendor renderer must emit non-empty commands for
    every verb the post-sales agent emits — guards against silent gaps.
    `cisco_iosxe` is excluded: it's a loud-stub in v2 (raises) until v3
    ships real IOS-XE templates."""
    verbs = [
        {"op": "reserve_capacity", "links": ["L-1"],
         "service_class": "real_time", "gbps": 10.0},
        {"op": "delta_reserve_capacity", "links": ["L-1"],
         "service_class": "real_time", "gbps_delta": 5.0},
        {"op": "release_capacity", "links": ["L-1"],
         "service_class": "real_time", "gbps": 10.0},
        {"op": "migrate_service_path", "from": ["L-1"], "to": ["L-2"]},
        {"op": "install_backup_path",
         "primary_links": ["L-1"], "backup_links": ["L-2"]},
        {"op": "remove_backup_path",
         "primary_links": ["L-1"], "backup_links": ["L-2"]},
        {"op": "set_interface_admin_state",
         "hostname": "PE-A", "interface": "Eth0", "state": "up"},
        {"op": "apply_qos_policy",
         "hostname": "PE-A", "interface": "Eth0", "policy_name": "EF-policy"},
    ]
    implemented = {k: v for k, v in VENDOR_RENDERERS.items() if k != "cisco_iosxe"}
    for vendor, renderer in implemented.items():
        for op in verbs:
            cmds = renderer(op, "PE-A", op.get("interface"))
            assert cmds, f"vendor {vendor} emitted no commands for {op['op']}"


def test_cisco_iosxe_renderer_is_loud_stub() -> None:
    """v2 IOS-XE renderer raises — IOS-XR-shaped CLI on an IOS-XE device
    fails at the parser. Better to fail loud than push wrong text."""
    from src.napi.write.renderer import VENDOR_RENDERERS, RenderingError
    iosxe = VENDOR_RENDERERS["cisco_iosxe"]
    with pytest.raises(RenderingError, match="cisco_iosxe renderer not implemented"):
        iosxe({"op": "reserve_capacity", "links": ["L-1"],
               "service_class": "real_time", "gbps": 10.0}, "PE-A", "Eth0")
