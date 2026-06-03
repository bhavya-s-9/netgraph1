"""Per-vendor CLI template loader.

Loads `src/napi/templates/{vendor}.yaml` per `01-vendor_templates_full.md`.
"""

from __future__ import annotations

import copy
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

TEMPLATES_DIR = Path(__file__).resolve().parent


@lru_cache(maxsize=8)
def _load_vendor_templates_cached(vendor: str) -> dict[str, Any]:
    path = TEMPLATES_DIR / f"{vendor}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"no templates for vendor {vendor!r}")
    return dict(yaml.safe_load(path.read_text(encoding="utf-8")))


def load_vendor_templates(vendor: str) -> dict[str, Any]:
    """Return the parsed template doc for a vendor.

    Shape: `{vendor: ..., templates: {intent_id: <cmd_list | dict[variant]>}}`.
    Returns a deep copy so callers cannot corrupt the lru_cache entry.
    """
    return copy.deepcopy(_load_vendor_templates_cached(vendor))


def get_template(vendor: str, intent_id: str) -> Any:
    """Return the raw template for one (vendor, intent). Raises if absent."""
    doc = load_vendor_templates(vendor)
    templates = doc.get("templates") or {}
    if intent_id not in templates:
        raise KeyError(f"vendor {vendor!r} has no template for {intent_id!r}")
    return templates[intent_id]


__all__ = ["TEMPLATES_DIR", "get_template", "load_vendor_templates"]
