"""Iter 11 C2 — POST /twin/sellable-bandwidth.

Thin wrapper over `src.twin.algorithms.sellable_bandwidth`. Returns the
NetoAI verdict shape (sellable_gbps + bottleneck + overlap_warning) per
`docs_netgraph/Neto Ai_Demo/netoai_analysis.md` § "Sellable bandwidth".

Redundancy spec follows the algorithm contract: `"none"` | `"k=N"`. The
demo's "full redundancy" → caller passes `"k=2"`.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.twin.algorithms import sellable_bandwidth

router = APIRouter(prefix="/twin", tags=["twin", "iter11"])


class SellableRequest(BaseModel):
    src: str = Field(min_length=1)
    dst: str = Field(min_length=1)
    redundancy: str = Field(
        default="none",
        description='"none" | "k=2" | "k=3" | "k=N"',
    )
    min_reliability_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    max_latency_ms: float | None = Field(default=None, ge=0.0)
    routing_mode: Literal["isis", "sr_policy", "flex_algo"] = "isis"


def _validate_redundancy(spec: str) -> str:
    if spec == "none":
        return spec
    if spec.startswith("k="):
        try:
            n = int(spec.split("=", 1)[1])
        except ValueError as e:
            raise HTTPException(
                400, {"error": "bad_redundancy", "value": spec}
            ) from e
        if n < 1 or n > 8:
            raise HTTPException(
                400, {"error": "redundancy_out_of_range", "value": spec}
            )
        return spec
    raise HTTPException(400, {"error": "bad_redundancy", "value": spec})


@router.post("/sellable-bandwidth")
async def post_sellable(body: SellableRequest) -> dict[str, Any]:
    if body.src == body.dst:
        raise HTTPException(
            400, {"error": "src_equals_dst", "src": body.src, "dst": body.dst}
        )
    redundancy = _validate_redundancy(body.redundancy)
    verdict = await sellable_bandwidth(
        body.src, body.dst,
        redundancy=redundancy,
        min_reliability_pct=body.min_reliability_pct,
        max_latency_ms=body.max_latency_ms,
    )
    return verdict.to_dict()


__all__ = ["router"]
