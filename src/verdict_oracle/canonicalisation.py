"""Field canonicalisation for verdict scoring.

Per `docs_netgraph/05-verdict_field_tolerance.md`. Loads
`aliases.yaml` (interface regex aliases, fault category aliases,
intent equivalence sets) and exposes pure functions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml  # type: ignore[import-untyped]

ALIASES_PATH = Path(__file__).resolve().parent / "aliases.yaml"


@dataclass(frozen=True, slots=True)
class _Aliases:
    interface_patterns: tuple[tuple[re.Pattern[str], str], ...]
    category_map: dict[str, str]
    intent_equivalence: dict[str, str]   # alias_intent -> canonical
    junos_prefixes: frozenset[str]


@lru_cache(maxsize=1)
def _load_aliases() -> _Aliases:
    raw = yaml.safe_load(ALIASES_PATH.read_text(encoding="utf-8"))
    interface_patterns: list[tuple[re.Pattern[str], str]] = [
        (re.compile(entry["pattern"], re.IGNORECASE), str(entry["replacement"]))
        for entry in raw.get("interface_aliases") or []
    ]
    category_map: dict[str, str] = {
        str(k).lower(): str(v)
        for k, v in (raw.get("category_aliases") or {}).items()
    }
    intent_eq_raw = raw.get("intent_equivalence_sets") or []
    intent_equivalence: dict[str, str] = {}
    for group in intent_eq_raw:
        canonical = str(group.get("canonical") or group.get("primary"))
        for alias in group.get("aliases") or []:
            intent_equivalence[str(alias)] = canonical
        intent_equivalence[canonical] = canonical
    junos_prefixes = frozenset(
        str(p).lower() for p in raw.get("junos_interface_prefixes") or []
    )
    return _Aliases(
        interface_patterns=tuple(interface_patterns),
        category_map=category_map,
        intent_equivalence=intent_equivalence,
        junos_prefixes=junos_prefixes,
    )


def canonical_hostname(h: str | None) -> str | None:
    if h is None:
        return None
    return h.strip().upper() or None


def canonical_interface(iface: str | None) -> str | None:
    if iface is None:
        return None
    s = iface.strip()
    if not s:
        return None
    aliases = _load_aliases()
    # Junos style — strip case but don't cross-vendor-alias `ge-/xe-/et-/ae`.
    lower = s.lower()
    for prefix in aliases.junos_prefixes:
        if lower.startswith(prefix + "-") or lower == prefix:
            return s
    for pattern, replacement in aliases.interface_patterns:
        m = pattern.match(s)
        if m:
            return pattern.sub(replacement, s)
    return s


def canonical_category(cat: str | None) -> str | None:
    if cat is None:
        return None
    return _load_aliases().category_map.get(cat.strip().lower(), cat.strip())


def canonical_intent(intent: str | None) -> str | None:
    if intent is None:
        return None
    return _load_aliases().intent_equivalence.get(intent, intent)


def intents_equivalent(a: str | None, b: str | None) -> bool:
    if a is None or b is None:
        return False
    return canonical_intent(a) == canonical_intent(b)


__all__ = [
    "canonical_category",
    "canonical_hostname",
    "canonical_intent",
    "canonical_interface",
    "intents_equivalent",
]
