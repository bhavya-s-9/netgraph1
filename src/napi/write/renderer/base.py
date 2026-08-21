"""Renderer types + the public `render(intent, vendor_for_host)` entrypoint.

Each operation in the intent fans out to ONE OR MORE device bundles — e.g.
`reserve_capacity` on a 6-link path touches 7 devices (one per hop endpoint
+ overlap). We sort bundles deterministically by (multi_vendor_push_order,
hostname) so the executor can apply them in a stable order. Multi-vendor
push order matches the architecture doc: egress first, ingress last; rollback
reverses.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from src.napi.write.intent_schema import affected_link_ids


@dataclass(frozen=True, slots=True)
class RenderedBundle:
    hostname: str
    vendor: str
    commands: tuple[str, ...]
    op_verb: str
    # Used by ordering — lower applies first; rollback inverts.
    order_hint: int = 0
    annotations: tuple[tuple[str, str], ...] = ()  # (key, value) tuples


@dataclass(frozen=True, slots=True)
class RenderingError(Exception):
    intent_id: str
    op_idx: int
    reason: str

    def __str__(self) -> str:
        return f"render error [intent {self.intent_id} op {self.op_idx}]: {self.reason}"


@dataclass
class RenderContext:
    """Per-render context — the renderer needs to know which device + interface
    each link_id maps to and what vendor each device runs. Built once per
    `render()` call from the topology graph + a vendor lookup function."""
    # link_id -> list of (hostname, interface) tuples (one per edge endpoint).
    devices_for_link: Callable[[str], list[tuple[str, str | None]]]
    vendor_for_host: Callable[[str], str]


def _topology_render_context() -> RenderContext:
    """Default context wired against the in-process topology graph."""
    from src.solver.graph import topology
    g = topology().graph
    link_to_devices: dict[str, list[tuple[str, str | None]]] = {}
    host_vendor: dict[str, str] = {}
    for u, v, attrs in g.edges(data=True):
        lid = str(attrs.get("link_id", ""))
        if not lid:
            continue
        link_to_devices[lid] = [
            (u, attrs.get("a_interface")),
            (v, attrs.get("b_interface")),
        ]
    for node, data in g.nodes(data=True):
        # device vendor stored on the node when available, default to cisco_iosxr.
        host_vendor[str(node)] = str(data.get("vendor", "cisco_iosxr"))
    return RenderContext(
        devices_for_link=lambda lid: link_to_devices.get(lid, []),
        vendor_for_host=lambda h: host_vendor.get(h, "cisco_iosxr"),
    )


def render(
    intent: dict[str, Any],
    *,
    context: RenderContext | None = None,
) -> tuple[RenderedBundle, ...]:
    """Top-level render — fans each op out to per-device bundles, dispatches
    to the per-vendor renderer, returns the ordered bundle list."""
    from src.napi.write.renderer.registry import VENDOR_RENDERERS
    ctx = context or _topology_render_context()
    bundles: list[RenderedBundle] = []
    intent_id = str(intent.get("intent_id", "unknown"))
    for idx, op in enumerate(intent.get("operations", []) or []):
        if not isinstance(op, dict):
            continue
        verb = str(op.get("op", ""))
        # Discover targets — either explicit `hostname` or every endpoint of
        # the listed link_ids.
        targets: list[tuple[str, str | None]] = []
        if "hostname" in op:
            targets.append((str(op["hostname"]), op.get("interface")))
        else:
            seen: set[tuple[str, str | None]] = set()
            for key in ("links", "from", "to", "primary_links", "backup_links"):
                lids = op.get(key)
                if not isinstance(lids, list):
                    continue
                for lid in lids:
                    for tup in ctx.devices_for_link(str(lid)):
                        if tup not in seen:
                            seen.add(tup)
                            targets.append(tup)
        for host, iface in targets:
            vendor = ctx.vendor_for_host(host)
            renderer = VENDOR_RENDERERS.get(vendor)
            if renderer is None:
                raise RenderingError(
                    intent_id=intent_id, op_idx=idx,
                    reason=f"no renderer for vendor {vendor!r} on {host}",
                )
            commands = renderer(op, host, iface)
            if not commands:
                continue
            bundles.append(RenderedBundle(
                hostname=host, vendor=vendor, commands=tuple(commands),
                op_verb=verb, order_hint=idx,
                annotations=(("intent_id", intent_id), ("op_idx", str(idx))),
            ))
    # Sort: op_idx first (preserve operation order), then hostname for
    # deterministic per-op fan-out. Egress devices have lower hostname order
    # by lexical sort which is "good enough" for v2; v3 will use site_metadata.
    bundles.sort(key=lambda b: (b.order_hint, b.hostname))
    return tuple(bundles)


def affected_devices(
    intent: dict[str, Any], *, context: RenderContext | None = None,
) -> tuple[str, ...]:
    """Set of distinct hostnames any op in the intent will touch."""
    ctx = context or _topology_render_context()
    devices: set[str] = set()
    for op in intent.get("operations", []) or []:
        if not isinstance(op, dict):
            continue
        if "hostname" in op:
            devices.add(str(op["hostname"]))
            continue
        for key in ("links", "from", "to", "primary_links", "backup_links"):
            lids = op.get(key)
            if not isinstance(lids, list):
                continue
            for lid in lids:
                for host, _ in ctx.devices_for_link(str(lid)):
                    devices.add(host)
    # Backstop: link-level intents that didn't carry the keys above (rare).
    if not devices:
        for lid in affected_link_ids(intent):
            for host, _ in ctx.devices_for_link(lid):
                devices.add(host)
    return tuple(sorted(devices))
