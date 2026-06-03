"""Reliability worst-case projection (Iter 10 B8).

Given a path set, project worst-case + mean 3-month availability. The
worst-case is the lowest-availability path (single-path-survives model);
the mean is the arithmetic mean across paths.

Assumption (documented in `ReliabilityReport.assumption`): per-link
availabilities are independent. Real networks have correlated failures
(shared conduits, shared power) — we surface that via the assumption
field so the consumer can flag it in the Markdown response.
"""

from __future__ import annotations

from src.twin.algorithms.types import Path, ReliabilityReport

ASSUMPTION_TEXT: str = (
    "per-link availabilities are independent; worst-case is the path "
    "with lowest product-of-link-availabilities (B8 model). Correlated "
    "failures (shared conduit / shared power) NOT modelled."
)


def reliability_projection(paths: list[Path] | tuple[Path, ...]) -> ReliabilityReport:
    """Worst-case + mean availability across the path set."""
    paths_tuple = tuple(paths)
    if not paths_tuple:
        return ReliabilityReport(
            worst_case_pct=0.0,
            mean_pct=0.0,
            per_path_pct=(),
            assumption=ASSUMPTION_TEXT,
        )

    per_path: list[float] = []
    for p in paths_tuple:
        rel = p.reliability_3m_pct
        if rel is None:
            # Missing data → treat as 0 for worst-case (don't oversell).
            per_path.append(0.0)
        else:
            per_path.append(rel)

    worst = min(per_path) if per_path else 0.0
    mean = sum(per_path) / len(per_path) if per_path else 0.0

    return ReliabilityReport(
        worst_case_pct=round(worst, 3),
        mean_pct=round(mean, 3),
        per_path_pct=tuple(round(x, 3) for x in per_path),
        assumption=ASSUMPTION_TEXT,
    )


__all__ = ["reliability_projection", "ASSUMPTION_TEXT"]
