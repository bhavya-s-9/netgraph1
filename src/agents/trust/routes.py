"""Trust-metrics REST surface — Iter 14 G3 (2026-06-01).

`GET /agents/trust-metrics` returns the six real-network signals
(Decision 1) in the field shape Iter 13's `<TrustPanel>` consumes.
The panel currently uses MOCK_TRUST; flipping it live = swap the mock
import for `agentsAPI.trustMetrics()`.

Tenant-scoped, inter-service-auth-gated like every other agents route
(`src.common.auth.register_common_middleware` does both).
"""

from __future__ import annotations

from fastapi import APIRouter

from src.agents.trust.metrics import TrustMetrics, compute_trust_metrics

router = APIRouter(tags=["agents", "trust"])


@router.get("/agents/trust-metrics")
async def trust_metrics_endpoint() -> dict:
    metrics: TrustMetrics = compute_trust_metrics()
    return metrics.to_dict()


__all__ = ["router"]
