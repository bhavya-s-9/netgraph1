"""Sim driver — posts commands to `/sim/remediate`.

Per `docs_netgraph/03-transport_contracts.md` + Iter 5 decision #3:
the sim grader validates command syntax against the vendor's command
grammar AND applies the state mutations. 200 = applied; 422 = rejected.
"""

from __future__ import annotations

import httpx

from src.common.config import settings
from src.napi.drivers.base import DriverProtocol, ExecutionResult


class SimDriver:
    """Real driver used in v1 — talks to the sim."""

    protocol: DriverProtocol = "sim_cli"

    async def execute(
        self,
        *,
        device: str,
        vendor: str,
        intent: str,
        commands: list[str],
        tenant_id: str | None = None,
    ) -> ExecutionResult:
        body = {
            "device": device,
            "vendor": vendor,
            "protocol": "ssh_cli",
            "intent": intent,
            "commands": commands,
        }
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(
                f"{settings.sim_base}/sim/remediate",
                json=body,
                headers={
                    "X-Inter-Service-Key": settings.inter_service_key,
                    "X-Tenant-Id": tenant_id or settings.default_tenant_id,
                },
            )
        try:
            payload: dict[str, object] = resp.json()
        except ValueError:
            payload = {"raw": resp.text}
        return ExecutionResult(
            accepted=resp.status_code == 200,
            status_code=resp.status_code,
            reason=str(payload.get("reason")) if "reason" in payload else None,
            raw_response=payload,
        )


__all__ = ["SimDriver"]
