"""Approval token tests."""

from __future__ import annotations

import pytest

from src.napi.plans import hash_token, mint_token, verify_token


@pytest.mark.fast
def test_mint_produces_distinct_tokens() -> None:
    a = mint_token()
    b = mint_token()
    assert a != b
    assert len(a) > 30
    assert len(b) > 30


@pytest.mark.fast
def test_hash_verify_round_trip() -> None:
    token = mint_token()
    hashed = hash_token(token)
    assert verify_token(token, hashed) is True
    assert verify_token("wrong-token", hashed) is False


@pytest.mark.fast
def test_verify_handles_garbage_hash() -> None:
    assert verify_token("anything", b"not-a-valid-bcrypt-hash") is False
