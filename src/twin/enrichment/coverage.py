"""Coverage-class lookup per site.

Per Iter 4 decision #2: derived from `src/sim/topology/cities.py`
where each Site dataclass now carries `coverage_class`. This module
exposes a tiny accessor so callers don't import the whole topology
package for a single field.
"""

from __future__ import annotations

from src.sim.topology.cities import ALL_SITES, CoverageClass


def coverage_class_for(site_id: str) -> CoverageClass | None:
    """Return urban/suburban/rural for a known site, or None."""
    for s in ALL_SITES:
        if s.id == site_id:
            return s.coverage_class
    return None


__all__ = ["coverage_class_for"]
