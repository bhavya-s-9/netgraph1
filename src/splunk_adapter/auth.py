"""HMAC + replay-window webhook authentication.

Splunk's "Webhook URL is a secret" approach is not sufficient — anyone who
sniffs traffic or finds a log line can replay. We require:

  X-Splunk-Timestamp:  unix seconds (server tolerates ±REPLAY_WINDOW_SECONDS)
  X-Splunk-Signature:  hex HMAC-SHA256 of f"{timestamp}.{body}" with shared secret

Audit gap #4: auth must NOT silently default to OFF. Behaviour:

  NETGRAPH_SPLUNK_HMAC_SECRET set   →  auth ON
  NETGRAPH_INSECURE_DEV=1           →  auth OFF (logged warning, only intended
                                       for local dev / test)
  both unset                        →  `assert_auth_configured()` raises at
                                       startup; the adapter refuses to start

This makes "no secret" a configuration error, not a silent vulnerability.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time
from dataclasses import dataclass
from typing import Final

REPLAY_WINDOW_SECONDS: Final[int] = 300  # 5 minutes
HEADER_TIMESTAMP: Final[str] = "x-splunk-timestamp"
HEADER_SIGNATURE: Final[str] = "x-splunk-signature"
ENV_SECRET: Final[str] = "NETGRAPH_SPLUNK_HMAC_SECRET"
ENV_INSECURE_DEV: Final[str] = "NETGRAPH_INSECURE_DEV"


@dataclass(frozen=True, slots=True)
class AuthOutcome:
    ok: bool
    reason: str | None = None


class AuthMisconfigured(RuntimeError):
    """Raised at startup when neither secret nor explicit-dev opt-in is set."""


def _current_secret() -> str | None:
    val = os.environ.get(ENV_SECRET)
    return val if val else None


def _insecure_dev_opt_in() -> bool:
    val = (os.environ.get(ENV_INSECURE_DEV) or "").strip().lower()
    return val in ("1", "true", "yes", "on")


def is_enabled() -> bool:
    return _current_secret() is not None


def assert_auth_configured() -> str:
    """Call at startup. Returns the mode string ('hmac' or 'insecure_dev'),
    or raises AuthMisconfigured.

    This makes 'forgot to set the secret in prod' a hard fail at boot rather
    than a silent open door.
    """
    if _current_secret() is not None:
        return "hmac"
    if _insecure_dev_opt_in():
        return "insecure_dev"
    raise AuthMisconfigured(
        f"webhook auth not configured: set {ENV_SECRET} for HMAC, or "
        f"{ENV_INSECURE_DEV}=1 to explicitly disable auth for local dev"
    )


def compute_signature(secret: str, timestamp: str, body: bytes) -> str:
    """`hex HMAC-SHA256(secret, f"{timestamp}.{body}")` — same shape clients sign."""
    mac = hmac.new(secret.encode("utf-8"), digestmod=hashlib.sha256)
    mac.update(timestamp.encode("utf-8"))
    mac.update(b".")
    mac.update(body)
    return mac.hexdigest()


def verify(
    headers: dict[str, str],
    body: bytes,
    *,
    now: float | None = None,
) -> AuthOutcome:
    """Verify HMAC + timestamp freshness. Returns ok=True if auth is disabled
    via the explicit insecure-dev opt-in, or no secret is configured (legacy
    callers — `assert_auth_configured` is the gate at startup)."""
    secret = _current_secret()
    if secret is None:
        return AuthOutcome(ok=True, reason="auth_disabled")

    h = {k.lower(): v for k, v in headers.items()}
    ts_raw = h.get(HEADER_TIMESTAMP)
    sig = h.get(HEADER_SIGNATURE)
    if not ts_raw or not sig:
        return AuthOutcome(ok=False, reason="missing_auth_headers")

    try:
        ts = int(ts_raw)
    except ValueError:
        return AuthOutcome(ok=False, reason="invalid_timestamp")

    now_s = now if now is not None else time.time()
    if abs(now_s - ts) > REPLAY_WINDOW_SECONDS:
        return AuthOutcome(ok=False, reason="replay_window_exceeded")

    expected = compute_signature(secret, ts_raw, body)
    if not hmac.compare_digest(expected, sig):
        return AuthOutcome(ok=False, reason="signature_mismatch")

    return AuthOutcome(ok=True)
