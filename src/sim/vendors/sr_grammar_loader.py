"""Load `<vendor>_sr_grammar.yaml` into a `dict[str, re.Pattern]`.

Per Iter 5 deep-gap C (2026-06-01). The SR command grammar lives in
YAML next to each vendor's `.py` model so the data-only YAML can be
hand-edited and reviewed in isolation from the Python code. This loader
compiles the regex patterns once at import time and merges them into the
vendor's existing `_GRAMMAR` table.

Schema (per existing `cisco_iosxr_sr_grammar.yaml` etc.):

    vendor: <id>
    source: <citation>
    count: <int>
    grammar:
      <key>:
        description: <str>
        pattern: <regex>
        fields: [<name>, ...]
        citation: <str>

The loader only needs `pattern` for runtime matching — the rest is
documentation. A missing YAML returns an empty dict (no SR grammar
extension); a malformed YAML raises at import time so a typo can't
silently shrink the grammar.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

_VENDORS_DIR = Path(__file__).resolve().parent


def _grammar_path(vendor_id: str) -> Path:
    return _VENDORS_DIR / f"{vendor_id}_sr_grammar.yaml"


@lru_cache(maxsize=8)
def load_sr_grammar(vendor_id: str) -> dict[str, re.Pattern[str]]:
    """Return `{key: compiled_regex}` for the vendor's SR grammar.

    Empty dict when the YAML file does not exist (e.g. cisco_iosxe,
    huawei_vrp, ericsson — vendors without an SR grammar landed yet).
    """
    path = _grammar_path(vendor_id)
    if not path.exists():
        return {}

    raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path.name}: top-level YAML must be a mapping")

    declared_vendor = raw.get("vendor")
    if declared_vendor != vendor_id:
        raise ValueError(
            f"{path.name}: vendor field {declared_vendor!r} does not match "
            f"loader vendor_id {vendor_id!r}"
        )

    grammar_block = raw.get("grammar")
    if not isinstance(grammar_block, dict):
        raise ValueError(f"{path.name}: missing/invalid `grammar` block")

    out: dict[str, re.Pattern[str]] = {}
    for key, body in grammar_block.items():
        if not isinstance(body, dict):
            raise ValueError(f"{path.name}: grammar.{key} must be a mapping")
        pattern = body.get("pattern")
        if not isinstance(pattern, str) or not pattern:
            raise ValueError(f"{path.name}: grammar.{key}.pattern must be a non-empty string")
        try:
            out[key] = re.compile(pattern)
        except re.error as e:
            raise ValueError(
                f"{path.name}: grammar.{key}.pattern is not a valid regex: {e}"
            ) from e
    return out


def merge_sr_grammar(
    vendor_id: str, existing: dict[str, re.Pattern[str]],
) -> dict[str, re.Pattern[str]]:
    """Return a new dict = existing ∪ SR-grammar. Existing keys win on
    collision — the per-vendor `.py` files are still the authoritative
    base grammar, the YAML only *adds* SR-specific keys."""
    sr = load_sr_grammar(vendor_id)
    merged = dict(sr)
    merged.update(existing)
    return merged


__all__ = ["load_sr_grammar", "merge_sr_grammar"]
