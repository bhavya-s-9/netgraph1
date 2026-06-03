"""Deterministic what-if engine.

Per Iter 4 decision #9 — NetAI-style coverage. Mutations include:
device down/up, link down/up, link metric change, site down, add device,
add link / upgrade, and service provisioning headroom queries.

LLM narration deferred to Iter 6.
"""

from __future__ import annotations

from src.twin.whatif.engine import WhatIfEngine, get_engine, reset_engine
from src.twin.whatif.mutations import Mutation, MutationKind

__all__ = [
    "Mutation",
    "MutationKind",
    "WhatIfEngine",
    "get_engine",
    "reset_engine",
]
