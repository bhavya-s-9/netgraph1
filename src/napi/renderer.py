"""Jinja2 renderer — intent + params + device → vendor command list.

Per `docs_netgraph/05-intent_catalogue.md` § "Render-time parameter
conversions" + the per-vendor template YAML. The renderer:

1. Picks the right template (with optional variant key like `ipv4_unicast`)
2. Applies vendor-specific parameter conversions (e.g. half_life_sec → half_life_min)
3. Substitutes via Jinja2 with sandboxed environment
4. Returns the resulting list of strings

Sandboxed: no external loaders, no arbitrary function calls, no autoescape
quirks. Templates are bundled with the package, not user-supplied.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from jinja2 import StrictUndefined
from jinja2.sandbox import SandboxedEnvironment

from src.common.logging import logger
from src.napi.catalogue import get_intent
from src.napi.templates import get_template


class RenderError(Exception):
    """Raised when rendering fails (missing param, unknown vendor, etc.)."""


_ENV = SandboxedEnvironment(
    undefined=StrictUndefined,
    autoescape=False,
    keep_trailing_newline=False,
    trim_blocks=True,
    lstrip_blocks=True,
)
# Intentionally expose Python's `enumerate` inside the sandboxed environment
# so templates can write `{% for i, cmd in commands | enumerate %}`. The
# SandboxedEnvironment blocks arbitrary callables by default; this is the
# only builtin we inject and it carries no security risk (read-only iteration).
_ENV.globals["enumerate"] = enumerate

# Per-vendor params that are optional in the catalogue but required by the
# template for specific vendors. Validated before rendering so the caller
# gets a clear 422 (via RenderError) instead of a StrictUndefined crash.
_VENDOR_REQUIRED: dict[str, dict[str, list[str]]] = {
    "apply_bgp_dampening": {
        "cisco_iosxe": ["local_as"],
        "cisco_iosxr": ["local_as"],
        "huawei_vrp": ["local_as"],
    },
    "apply_prefix_filter": {
        "cisco_iosxe": ["local_as"],
        "cisco_iosxr": ["local_as"],
    },
    "apply_rpki_filter": {
        "cisco_iosxe": ["local_as"],
        "cisco_iosxr": ["local_as"],
    },
}


def _apply_conversions(intent_id: str, params: dict[str, Any]) -> dict[str, Any]:
    """Per `05-intent_catalogue.md` § render-time conversions."""
    out = dict(params)
    if intent_id == "apply_bgp_dampening":
        hls = out.get("half_life_sec")
        if isinstance(hls, int | float):
            out.setdefault("half_life_min", int(hls) // 60)
        mss = out.get("max_suppress_sec")
        if isinstance(mss, int | float):
            out.setdefault("max_suppress_min", int(mss) // 60)
    if intent_id == "unsuppress_bgp_prefix":
        prefix = out.get("prefix")
        if isinstance(prefix, str) and "/" in prefix:
            net, mask = prefix.split("/", 1)
            out.setdefault("prefix_network", net)
            out.setdefault("prefix_mask", mask)
    if intent_id == "apply_prefix_filter":
        out.setdefault("list_name", f"plf_{out.get('neighbor_ip', 'x').replace('.', '_')}")
    if intent_id == "disable_offending_port":
        out.setdefault("timestamp_iso", datetime.now(tz=UTC).strftime("%Y%m%dT%H%M%SZ"))
    return out


def _select_template(intent_id: str, raw: Any, params: dict[str, Any]) -> list[str]:
    """Resolve variant maps (e.g. clear_bgp_neighbor by address_family)."""
    if isinstance(raw, list):
        return [str(x) for x in raw]
    if isinstance(raw, dict):
        # Variant maps are keyed by an enum param (`address_family`, etc.).
        # We try the common keys; first match wins.
        for key in ("address_family", "direction", "level", "variant"):
            value = params.get(key)
            if isinstance(value, str) and value in raw:
                inner = raw[value]
                if isinstance(inner, list):
                    return [str(x) for x in inner]
        raise RenderError(
            f"template for {intent_id!r} is a variant map but no matching "
            f"key found in params (tried address_family/direction/level/variant)"
        )
    raise RenderError(f"unexpected template shape for {intent_id!r}: {type(raw)}")


def render(
    intent_id: str,
    *,
    vendor: str,
    params: dict[str, Any],
) -> list[str]:
    """Return rendered command list for one (intent, vendor)."""
    intent = get_intent(intent_id)
    if vendor not in intent.vendors:
        raise RenderError(
            f"intent {intent_id!r} not supported on vendor {vendor!r} "
            f"(supported: {intent.vendors})"
        )
    # Validate per-vendor required params before StrictUndefined can raise.
    for req in _VENDOR_REQUIRED.get(intent_id, {}).get(vendor, []):
        if req not in params:
            raise RenderError(
                f"intent {intent_id!r} requires param {req!r} for vendor {vendor!r}"
            )
    raw = get_template(vendor, intent_id)
    enriched = _apply_conversions(intent_id, params)
    commands_raw = _select_template(intent_id, raw, enriched)
    out: list[str] = []
    for line in commands_raw:
        try:
            rendered = _ENV.from_string(line).render(**enriched)
        except Exception as e:
            logger.bind(process="napi").warning(
                "render failed", intent=intent_id, vendor=vendor, error=str(e)
            )
            raise RenderError(
                f"render failed for {intent_id!r}/{vendor!r}: {e}"
            ) from e
        # Skip blank lines from Jinja control blocks.
        for sub_line in str(rendered).splitlines():
            stripped = sub_line.rstrip()
            if stripped:
                out.append(stripped)
    return out


__all__ = ["RenderError", "render"]
