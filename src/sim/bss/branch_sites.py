"""Branch-site loader + BRANCH_CE generator.

Each anchor's branch sites become BRANCH_CE devices (off-POP, customer-owned
locations). Service paths originate from these branch CEs through local
incumbent last-mile to the nearest Orange POP.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

_YAML = Path(__file__).resolve().parents[3] / "data" / "customer_branch_sites_v2.yaml"


@dataclass(frozen=True, slots=True)
class BranchSite:
    customer_id: str
    country: str
    count: int
    nearest_pop: str


@lru_cache(maxsize=1)
def all_branch_sites() -> tuple[BranchSite, ...]:
    raw = yaml.safe_load(_YAML.read_text(encoding="utf-8"))
    out: list[BranchSite] = []
    for cust_id, entries in (raw["branches"] or {}).items():
        for e in entries:
            out.append(BranchSite(
                customer_id=cust_id,
                country=e["country"],
                count=int(e["count"]),
                nearest_pop=e["nearest_pop"],
            ))
    return tuple(out)


def branches_for_customer(customer_id: str) -> tuple[BranchSite, ...]:
    return tuple(b for b in all_branch_sites() if b.customer_id == customer_id)


def total_branch_count() -> int:
    return sum(b.count for b in all_branch_sites())


__all__ = [
    "BranchSite",
    "all_branch_sites",
    "branches_for_customer",
    "total_branch_count",
]
