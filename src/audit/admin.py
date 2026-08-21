"""GDPR / audit admin gate.

Audit #8: the previous erase route accepted any non-empty `X-Admin-Id`.
Now an admin id must match the `NETGRAPH_GDPR_ADMINS` allowlist (comma-
separated). In `NETGRAPH_INSECURE_DEV` mode any non-empty id is accepted
(same convention as napi/read auth) so tests + the demo work without
config; production must populate the env var.

v3 swap: the allowlist becomes an Entra ID group membership check
(claim `group=gdpr_erasure_authority`) — the gate signature stays.
"""

from __future__ import annotations

import os
from typing import Literal

GDPR_ADMINS_ENV = "NETGRAPH_GDPR_ADMINS"
INSECURE_DEV_ENV = "NETGRAPH_INSECURE_DEV"

AdminRole = Literal["gdpr_erasure_authority", "unknown"]


def _allowlist() -> frozenset[str]:
    raw = os.environ.get(GDPR_ADMINS_ENV, "")
    return frozenset(p.strip() for p in raw.split(",") if p.strip())


def _insecure_dev_opt_in() -> bool:
    return (os.environ.get(INSECURE_DEV_ENV) or "").strip().lower() in (
        "1", "true", "yes", "on",
    )


def admin_role_for(admin_id: str) -> AdminRole:
    """Resolve admin_id → role. v2: env-driven allowlist; v3: Entra ID
    group claim. Returns 'unknown' when the gate refuses."""
    if not admin_id:
        return "unknown"
    allow = _allowlist()
    if admin_id in allow:
        return "gdpr_erasure_authority"
    if _insecure_dev_opt_in() and not allow:
        # Dev-mode pass: any non-empty id works ONLY when no allowlist
        # was configured. Setting the env var (even to a list that
        # excludes the presented id) opts out of the dev-mode fallback.
        return "gdpr_erasure_authority"
    return "unknown"


def is_gdpr_admin(admin_id: str) -> bool:
    return admin_role_for(admin_id) == "gdpr_erasure_authority"
