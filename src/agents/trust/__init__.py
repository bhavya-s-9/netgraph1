"""Trust signals package — Iter 14 G3 (2026-06-01).

Surfaces the six real-network trust signals per Decision 1
(2026-06-01) — NOT Verdict Oracle (which remains a sim-only,
isolated-trust-band judge per ADR-0013).

The six signals:
  1. NAPI confirmation pass rate    (post-execution sanity check)
  2. Operator override rate         (manual safety-rule overrides)
  3. Rollback rate                  (executed plans rolled back)
  4. Customer-impact calibration    (predicted vs realised impact)
  5. Audit-chain integrity status   (hash chain verification)
  6. Model card                     (LLM provenance + eval status)

Iter 13 E11 TrustPanel consumes `GET /agents/trust-metrics` once the
panel is wired to live data (today it still uses MOCK_TRUST).
"""

from src.agents.trust.metrics import (
    TrustMetrics,
    compute_trust_metrics,
)

__all__ = ["TrustMetrics", "compute_trust_metrics"]
