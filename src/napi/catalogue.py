"""Intent catalogue loader.

Loads `src/napi/intent_catalogue.yaml` per `05-intent_catalogue.md`,
validates against Pydantic models, and exposes a singleton accessor.

The catalogue is the source of truth for every NAPI write: vendor
coverage, params, preconditions, postconditions, reversal map, safety
class, default SLA.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml  # type: ignore[import-untyped]
from pydantic import BaseModel, ConfigDict, Field, field_validator

SafetyClass = Literal["low_risk", "medium_risk", "high_risk", "non_reversible"]
PARAM_TYPES: tuple[str, ...] = ("str", "int", "float", "bool", "enum", "cidr", "uuid")
INTENT_ID_RE = re.compile(r"^[a-z][a-z0-9_]+$")

CATALOGUE_PATH = Path(__file__).resolve().parent / "intent_catalogue.yaml"


class IntentParam(BaseModel):
    """One typed parameter of an intent."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    type: str = "str"
    required: bool = True
    default: Any = None
    values: list[str] | None = None    # for enum


class Intent(BaseModel):
    """One intent catalogue entry."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str
    description: str = Field(min_length=5)
    params: dict[str, IntentParam] = Field(default_factory=dict)
    preconditions: list[str] = Field(default_factory=list)
    postconditions: list[str] = Field(default_factory=list)
    reversal_intent: str | None = None
    vendors: list[str] = Field(min_length=1)
    safety_class: SafetyClass
    default_sla_sec: int = Field(ge=1, le=3600)

    @field_validator("id")
    @classmethod
    def _check_id(cls, v: str) -> str:
        if not INTENT_ID_RE.match(v):
            raise ValueError(f"bad intent id: {v!r}")
        return v


class IntentCatalogue(BaseModel):
    """Container."""

    model_config = ConfigDict(extra="allow")

    intents: list[Intent] = Field(min_length=1)
    reversal_map: dict[str, str] = Field(default_factory=dict)


@lru_cache(maxsize=1)
def load_catalogue(path: Path = CATALOGUE_PATH) -> IntentCatalogue:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return IntentCatalogue.model_validate(raw)


def get_intent(intent_id: str) -> Intent:
    for intent in load_catalogue().intents:
        if intent.id == intent_id:
            return intent
    raise KeyError(f"unknown intent: {intent_id!r}")


def list_intent_ids() -> list[str]:
    return [i.id for i in load_catalogue().intents]


def intent_supports_vendor(intent_id: str, vendor: str) -> bool:
    return vendor in get_intent(intent_id).vendors


__all__ = [
    "CATALOGUE_PATH",
    "Intent",
    "IntentCatalogue",
    "IntentParam",
    "SafetyClass",
    "get_intent",
    "intent_supports_vendor",
    "list_intent_ids",
    "load_catalogue",
]
