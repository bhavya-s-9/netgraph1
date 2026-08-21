"""Seeded reproducibility primitive.

Same seed → byte-identical topology + audit hash. Each stream label gives a
sub-stream so different parts of the builder don't compete for randomness.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PRNG:
    seed: int

    def stream(self, label: str) -> random.Random:
        """Return a fresh Random seeded by (master, label) hash."""
        h = hashlib.sha256(f"{self.seed}:{label}".encode("utf-8")).digest()
        sub_seed = int.from_bytes(h[:8], "big", signed=False)
        return random.Random(sub_seed)


__all__ = ["PRNG"]
