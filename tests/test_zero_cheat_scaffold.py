"""Iter 0 zero-cheat sanity test.

Confirms northbound endpoints do not contain fault-state keywords in their
response bodies. Real enforcement lands in Iter 2 once fault injection is
wired; this scaffold just guards against accidental introductions.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

FORBIDDEN_KEYWORDS = ("fault_id", "is_faulty", "active_fault", "fault_label")


@pytest.mark.fast
@pytest.mark.parametrize(
    "module_path",
    [
        "src.sim.main",
        "src.ingest.main",
        "src.twin.main",
        "src.napi.main",
        "src.agents.main",
    ],
)
def test_root_responses_do_not_leak_fault_state(module_path: str) -> None:
    import importlib

    mod = importlib.import_module(module_path)
    client = TestClient(mod.app)

    for path in ("/health", "/ready", "/metrics"):
        body = client.get(path).text.lower()
        for kw in FORBIDDEN_KEYWORDS:
            assert kw not in body, f"{module_path}{path} leaked {kw!r}"
