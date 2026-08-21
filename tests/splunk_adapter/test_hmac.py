"""HMAC + replay-window webhook auth."""

from __future__ import annotations

import time

import pytest

from src.splunk_adapter.auth import (
    REPLAY_WINDOW_SECONDS,
    compute_signature,
    is_enabled,
    verify,
)


@pytest.fixture
def with_secret(monkeypatch: pytest.MonkeyPatch) -> str:
    secret = "test-secret-123"
    monkeypatch.setenv("NETGRAPH_SPLUNK_HMAC_SECRET", secret)
    return secret


def test_auth_off_when_env_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NETGRAPH_SPLUNK_HMAC_SECRET", raising=False)
    assert is_enabled() is False
    outcome = verify({}, b"{}")
    assert outcome.ok is True


def test_valid_signature_passes(with_secret: str) -> None:
    body = b'{"host":"x","sourcetype":"y"}'
    ts = str(int(time.time()))
    sig = compute_signature(with_secret, ts, body)
    outcome = verify(
        {"x-splunk-timestamp": ts, "x-splunk-signature": sig},
        body,
    )
    assert outcome.ok is True


def test_wrong_signature_rejected(with_secret: str) -> None:
    body = b'{"host":"x","sourcetype":"y"}'
    ts = str(int(time.time()))
    outcome = verify(
        {"x-splunk-timestamp": ts, "x-splunk-signature": "deadbeef"},
        body,
    )
    assert outcome.ok is False
    assert outcome.reason == "signature_mismatch"


def test_missing_headers_rejected(with_secret: str) -> None:
    outcome = verify({}, b"{}")
    assert outcome.ok is False
    assert outcome.reason == "missing_auth_headers"


def test_old_timestamp_rejected(with_secret: str) -> None:
    body = b"{}"
    now = time.time()
    old_ts = str(int(now - REPLAY_WINDOW_SECONDS - 60))
    sig = compute_signature(with_secret, old_ts, body)
    outcome = verify(
        {"x-splunk-timestamp": old_ts, "x-splunk-signature": sig},
        body,
        now=now,
    )
    assert outcome.ok is False
    assert outcome.reason == "replay_window_exceeded"


def test_future_timestamp_outside_window_rejected(with_secret: str) -> None:
    body = b"{}"
    now = time.time()
    future_ts = str(int(now + REPLAY_WINDOW_SECONDS + 60))
    sig = compute_signature(with_secret, future_ts, body)
    outcome = verify(
        {"x-splunk-timestamp": future_ts, "x-splunk-signature": sig},
        body,
        now=now,
    )
    assert outcome.ok is False


def test_replay_within_window_accepted(with_secret: str) -> None:
    """Replay protection is about the timestamp window, not nonce uniqueness."""
    body = b'{"host":"x","sourcetype":"y"}'
    ts = str(int(time.time()))
    sig = compute_signature(with_secret, ts, body)
    out_a = verify({"x-splunk-timestamp": ts, "x-splunk-signature": sig}, body)
    out_b = verify({"x-splunk-timestamp": ts, "x-splunk-signature": sig}, body)
    assert out_a.ok and out_b.ok  # the window is the bound; nonce store deferred


def test_invalid_timestamp_format(with_secret: str) -> None:
    outcome = verify(
        {"x-splunk-timestamp": "not-a-number", "x-splunk-signature": "x"},
        b"{}",
    )
    assert outcome.ok is False
    assert outcome.reason == "invalid_timestamp"
