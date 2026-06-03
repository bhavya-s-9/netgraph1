"""Approval token mint + verify.

Per `docs_netgraph/05-approval_flow.md` § Token format:
- 32-byte URL-safe random via `secrets.token_urlsafe`
- Stored in DB as bcrypt hash
- Compared via `bcrypt.checkpw` (constant-time inside the lib)
- Plain token returned to client once at approval; never re-readable
"""

from __future__ import annotations

import secrets

import bcrypt


def mint_token() -> str:
    """Return a fresh URL-safe random token (single-use)."""
    return secrets.token_urlsafe(32)


def hash_token(plain: str) -> bytes:
    """Return the bcrypt hash of the plain token."""
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt(rounds=12))


def verify_token(plain: str, hashed: bytes) -> bool:
    """Constant-time compare of plain ↔ hashed."""
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed)
    except (ValueError, TypeError):
        return False


__all__ = ["hash_token", "mint_token", "verify_token"]
