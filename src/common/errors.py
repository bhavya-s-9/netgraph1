"""Domain error types used across processes."""

from __future__ import annotations


class NetgraphError(Exception):
    """Base class for all NetGraph-defined exceptions."""


class ConfigError(NetgraphError):
    """Configuration is invalid or required environment is missing."""


class TenantError(NetgraphError):
    """Tenant header missing, unknown, or cross-tenant access denied."""


class IdempotencyConflict(NetgraphError):
    """Idempotency-Key reused with a different request body."""


class ZeroCheatViolation(NetgraphError):
    """A northbound response leaked sim-internal fault state.

    Raised by tests; never raised at runtime in production code.
    """


class TopologyValidationError(NetgraphError):
    """Generated topology failed post-build validation."""


class UnknownSelectorError(NetgraphError):
    """Cascade resolver encountered an unrecognised symbolic target."""


class SafetyBlocked(NetgraphError):
    """Safety constraint rejected a plan."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ToolLoopExhausted(NetgraphError):
    """LLM tool loop exceeded MAX_TOOL_ROUNDS without converging."""


class AuditChainBroken(NetgraphError):
    """Audit chain verification found a broken row."""

    def __init__(self, seq: int) -> None:
        super().__init__(f"audit chain broken at seq={seq}")
        self.seq = seq


__all__ = [
    "AuditChainBroken",
    "ConfigError",
    "IdempotencyConflict",
    "NetgraphError",
    "SafetyBlocked",
    "TenantError",
    "ToolLoopExhausted",
    "TopologyValidationError",
    "UnknownSelectorError",
    "ZeroCheatViolation",
]
