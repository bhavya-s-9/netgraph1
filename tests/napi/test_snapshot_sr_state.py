"""Snapshot SR / FlexAlgo capture surface — Iter 5 deep-gap B.

The two checks here don't need a live Postgres / Neo4j:

  1. The snapshot module's restore loop iterates a property tuple that
     includes `sr_policies` and `flex_algo`.
  2. The snapshot module's documented payload contract (asserted in
     `test_snapshot_round_trip.test_snapshot_payload_is_comprehensive`)
     now covers SR + FlexAlgo too — pinned here so future edits don't
     silently drop them.
"""

from __future__ import annotations

import inspect

import pytest

from src.napi.snapshots import store as snap_store


@pytest.mark.fast
def test_restore_pushes_sr_policies_and_flex_algo() -> None:
    """Static inspection of the `restore()` source — the rollback
    property tuple must contain `sr_policies` and `flex_algo`."""
    src = inspect.getsource(snap_store.restore)
    assert '"sr_policies"' in src
    assert '"flex_algo"' in src


@pytest.mark.fast
def test_fetch_device_snapshot_carries_sr_state() -> None:
    """`_fetch_device_snapshot` must read `sr_policies` + `flex_algo`
    out of the sim body and include them in the snapshot payload."""
    src = inspect.getsource(snap_store._fetch_device_snapshot)
    assert 'sim_body.get("sr_policies")' in src
    assert 'sim_body.get("flex_algo")' in src
    assert '"sr_policies":' in src
    assert '"flex_algo":' in src
