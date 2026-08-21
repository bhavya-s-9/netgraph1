"""HITL approval token issue / verify / consume."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.napi.write.approval_token import (
    ApprovalTokenStore,
    scope_for_intent_kind,
)
from src.napi.write.approval_token import (
    store as token_store,
)


@pytest.fixture(autouse=True)
def _reset() -> None:
    token_store().reset()


def test_issue_returns_raw_token_and_records_hash() -> None:
    issued = token_store().issue(
        operator="alice", role="postsales_authority", scope="postsales_change",
    )
    assert issued.raw_token
    assert issued.token_id.startswith("tok-")
    rec = token_store().get(issued.token_id)
    assert rec is not None
    assert rec.token_hash != issued.raw_token  # hashed, not stored raw


def test_issue_rejects_role_scope_mismatch() -> None:
    with pytest.raises(ValueError):
        token_store().issue(
            operator="alice", role="presales_authority", scope="postsales_change",
        )


def test_verify_passes_with_correct_inputs() -> None:
    issued = token_store().issue(
        operator="alice", role="postsales_authority", scope="postsales_change",
    )
    rec = token_store().verify(
        token_id=issued.token_id,
        raw_token=issued.raw_token,
        required_scope="postsales_change",
    )
    assert rec is not None
    assert rec.operator == "alice"


def test_verify_rejects_wrong_scope() -> None:
    issued = token_store().issue(
        operator="alice", role="postsales_authority", scope="postsales_change",
    )
    # Operator presents a postsales_change token but caller asks for catalog_write.
    rec = token_store().verify(
        token_id=issued.token_id,
        raw_token=issued.raw_token,
        required_scope="catalog_write",
    )
    assert rec is None


def test_verify_rejects_expired_token() -> None:
    issued = token_store().issue(
        operator="alice", role="postsales_authority", scope="postsales_change",
    )
    far_future = datetime.now(UTC) + timedelta(hours=2)
    rec = token_store().verify(
        token_id=issued.token_id, raw_token=issued.raw_token,
        required_scope="postsales_change", now=far_future,
    )
    assert rec is None


def test_consume_then_verify_returns_none() -> None:
    issued = token_store().issue(
        operator="alice", role="postsales_authority", scope="postsales_change",
    )
    assert token_store().consume(issued.token_id) is True
    rec = token_store().verify(
        token_id=issued.token_id, raw_token=issued.raw_token,
        required_scope="postsales_change",
    )
    assert rec is None


def test_emergency_token_has_short_ttl() -> None:
    standard = token_store().issue(
        operator="alice", role="postsales_authority", scope="postsales_change",
        emergency=False,
    )
    emergency = token_store().issue(
        operator="alice", role="postsales_authority", scope="postsales_change",
        emergency=True,
    )
    assert standard.expires_at - emergency.expires_at >= timedelta(minutes=15)


def test_require_network_change_role_blocks_postsales_token() -> None:
    issued = token_store().issue(
        operator="alice", role="postsales_authority", scope="postsales_change",
    )
    # Backbone push presents a postsales_authority token → must be rejected.
    rec = token_store().verify(
        token_id=issued.token_id, raw_token=issued.raw_token,
        required_scope="postsales_change", require_network_change_role=True,
    )
    assert rec is None


def test_network_change_authority_clears_backbone_gate() -> None:
    issued = token_store().issue(
        operator="alice", role="network_change_authority", scope="postsales_change",
    )
    rec = token_store().verify(
        token_id=issued.token_id, raw_token=issued.raw_token,
        required_scope="postsales_change", require_network_change_role=True,
    )
    assert rec is not None
    assert rec.role == "network_change_authority"


def test_scope_for_intent_kind_covers_postsales_kinds() -> None:
    assert scope_for_intent_kind("bandwidth_upgrade") == "postsales_change"
    assert scope_for_intent_kind("rollback_path_swap") == "postsales_change"
    assert scope_for_intent_kind("mitigation_reroute") == "mitigation_push"
    assert scope_for_intent_kind("unknown_kind") is None


def test_verify_and_claim_blocks_concurrent_second_call() -> None:
    """Audit #2 — verify-vs-consume window. Two concurrent executes that
    each present the same token must NOT both pass. verify_and_claim
    consumes on the first successful claim; the second returns None."""
    issued = token_store().issue(
        operator="alice", role="postsales_authority", scope="postsales_change",
    )
    first = token_store().verify_and_claim(
        token_id=issued.token_id, raw_token=issued.raw_token,
        required_scope="postsales_change",
    )
    second = token_store().verify_and_claim(
        token_id=issued.token_id, raw_token=issued.raw_token,
        required_scope="postsales_change",
    )
    assert first is not None
    assert second is None  # already consumed by the first claim


def test_verify_after_claim_returns_none() -> None:
    """Plain verify (peek) returns None once the token is claimed."""
    issued = token_store().issue(
        operator="alice", role="postsales_authority", scope="postsales_change",
    )
    token_store().verify_and_claim(
        token_id=issued.token_id, raw_token=issued.raw_token,
        required_scope="postsales_change",
    )
    assert token_store().verify(
        token_id=issued.token_id, raw_token=issued.raw_token,
        required_scope="postsales_change",
    ) is None


def test_per_store_isolation() -> None:
    a = ApprovalTokenStore()
    b = ApprovalTokenStore()
    issued = a.issue(operator="alice", role="postsales_authority",
                     scope="postsales_change")
    # Token from a should not verify in b.
    assert b.verify(token_id=issued.token_id, raw_token=issued.raw_token,
                    required_scope="postsales_change") is None
