"""Twin poll loop — verify intent postconditions converged.

Per `06-algorithm_notes.md` § Convergence detection + Iter 5 decision
#4 (NetoAI closed-loop pattern). Poll Twin every `poll_sec` for up to
`sla_sec`; transitions plan to CONFIRMED on match, else ROLLED_BACK +
trigger snapshot restore.
"""

from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from src.common.config import settings
from src.common.logging import logger
from src.napi.catalogue import get_intent

ConfirmationOutcome = Literal["CONVERGED", "TIMEOUT", "ERROR"]


@dataclass(slots=True)
class ConfirmationResult:
    outcome: ConfirmationOutcome
    sla_sec: int
    elapsed_sec: float
    polls: int
    last_state: dict[str, Any] | None = None
    reason: str | None = None


async def _fetch_device(device: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=4.0) as client:
        resp = await client.get(
            f"{settings.twin_base}/topology/device/{device}",
            headers={
                "X-Inter-Service-Key": settings.inter_service_key,
                "X-Tenant-Id": settings.default_tenant_id,
            },
        )
        resp.raise_for_status()
        body: dict[str, Any] = resp.json()
        return body


def _postcondition_matches(
    intent_id: str,
    params: dict[str, Any],
    device_state: dict[str, Any],
) -> bool:
    """Iter-5 minimal postcondition checker.

    Each intent's postconditions list in the catalogue is a list of
    canonical expressions (e.g. `interface.oper_status == "UP"`). The
    full DSL evaluator (`src/napi/safety/expr.py`) handles them.
    """
    from src.napi.safety.expr import evaluate_expression
    from src.napi.safety.functions import FUNCTIONS

    intent = get_intent(intent_id)
    interface_name = params.get("interface")
    interface = (device_state.get("interfaces") or {}).get(interface_name) if interface_name else None
    # Precheck: if the intent requires an interface that doesn't appear in the
    # device state, postconditions can NEVER be met — return early rather than
    # letting DSL evaluate against {} which can falsely converge on expressions
    # like `interface.oper_status != "DOWN"` (None != "DOWN" is True).
    if interface_name and interface is None:
        return False
    # Spread params first so device-state keys overwrite raw param scalars.
    # In particular, ctx["interface"] must be the state dict, not the
    # interface-name string from params — otherwise DSL expressions like
    # `interface.oper_status == "UP"` evaluate against the string and
    # always return False, causing spurious TIMEOUT + rollback.
    ctx: dict[str, Any] = {
        **params,
        "device": device_state,
        "interface": interface or {},
    }
    for clause in intent.postconditions:
        try:
            if not evaluate_expression(clause, ctx, functions=FUNCTIONS):
                return False
        except Exception:
            return False
    return True


async def confirm(
    *,
    intent_id: str,
    device: str,
    params: dict[str, Any],
    sla_sec: int | None = None,
    poll_sec: float = 5.0,
) -> ConfirmationResult:
    """Poll Twin until the intent's postcondition matches or SLA expires."""
    if sla_sec is None:
        sla_sec = get_intent(intent_id).default_sla_sec
    deadline = time.monotonic() + sla_sec
    polls = 0
    consecutive_errors = 0
    last_state: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        polls += 1
        try:
            last_state = await _fetch_device(device)
            consecutive_errors = 0
        except httpx.HTTPError as e:
            consecutive_errors += 1
            logger.bind(process="napi").warning(
                "confirm: twin fetch failed",
                device=device, error=str(e), poll=polls,
                consecutive_errors=consecutive_errors,
            )
            await asyncio.sleep(poll_sec + random.uniform(0, 0.5 * poll_sec))
            continue
        if _postcondition_matches(intent_id, params, last_state):
            elapsed = sla_sec - max(0.0, deadline - time.monotonic())
            return ConfirmationResult(
                outcome="CONVERGED",
                sla_sec=sla_sec,
                elapsed_sec=round(elapsed, 3),
                polls=polls,
                last_state=last_state,
            )
        await asyncio.sleep(poll_sec + random.uniform(0, 0.5 * poll_sec))

    # Distinguish Twin-down (all polls failed) from genuine non-convergence.
    if consecutive_errors == polls:
        return ConfirmationResult(
            outcome="ERROR",
            sla_sec=sla_sec,
            elapsed_sec=float(sla_sec),
            polls=polls,
            reason=f"Twin unreachable for all {polls} poll(s) of {intent_id!r}",
        )
    return ConfirmationResult(
        outcome="TIMEOUT",
        sla_sec=sla_sec,
        elapsed_sec=float(sla_sec),
        polls=polls,
        last_state=last_state,
        reason=f"postconditions for {intent_id!r} not met within {sla_sec}s",
    )


__all__ = ["ConfirmationOutcome", "ConfirmationResult", "confirm"]
