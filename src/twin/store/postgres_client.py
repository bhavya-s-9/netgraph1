"""Async Postgres helper for Twin reads.

Customers, services, tickets, BSS data live in Postgres (per
`04-data_model.md`). This module gives Twin a small async query helper
so the TMF-638/629 endpoints don't drag in the full SQLAlchemy stack.

Uses `psycopg` v3 async; one connection pool per process.
"""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import psycopg
import psycopg_pool

from src.common.config import settings


def _async_dsn() -> str:
    """Strip SQLAlchemy `+psycopg` driver prefix if present."""
    dsn = settings.postgres_dsn
    if dsn.startswith("postgresql+psycopg://"):
        return dsn.replace("postgresql+psycopg://", "postgresql://", 1)
    return dsn


@dataclass(slots=True)
class PgHealth:
    reachable: bool
    error: str | None = None


class PostgresStore:
    """Per-process async connection pool."""

    def __init__(self) -> None:
        self._pool: psycopg_pool.AsyncConnectionPool | None = None

    async def connect(self) -> None:
        if self._pool is not None:
            return
        self._pool = psycopg_pool.AsyncConnectionPool(
            conninfo=_async_dsn(),
            min_size=1,
            max_size=8,
            open=False,
        )
        await self._pool.open(wait=True)

    async def aclose(self) -> None:
        if self._pool is not None:
            with contextlib.suppress(Exception):
                await self._pool.close()
        self._pool = None

    async def health(self) -> PgHealth:
        try:
            if self._pool is None:
                await self.connect()
            assert self._pool is not None
            async with self._pool.connection() as conn, conn.cursor() as cur:
                await cur.execute("SELECT 1")
                row = await cur.fetchone()
                if row and row[0] == 1:
                    return PgHealth(reachable=True)
                return PgHealth(reachable=False, error="unexpected_response")
        except Exception as e:
            return PgHealth(reachable=False, error=str(e))

    @contextlib.asynccontextmanager
    async def conn(self) -> AsyncIterator[psycopg.AsyncConnection]:
        if self._pool is None:
            await self.connect()
        assert self._pool is not None
        async with self._pool.connection() as c:
            yield c

    # ---- customer/service reads ------------------------------------

    async def list_customers(
        self, *, limit: int = 1000, tenant_id: str | None = None,
    ) -> list[dict[str, Any]]:
        tid = tenant_id or settings.default_tenant_id
        async with self.conn() as c, c.cursor() as cur:
            await cur.execute(
                """
                SELECT id, name, region, country, language, sla_tier,
                       contact_methods, contract_state, current_nps,
                       contract_monthly_eur, metadata
                FROM customers
                WHERE COALESCE(tenant_id::text, %s) = %s
                LIMIT %s
                """,
                (tid, tid, limit),
            )
            cols = [d.name for d in (cur.description or [])]
            return [
                dict(zip(cols, row, strict=False))
                async for row in cur
            ]

    async def get_customer(
        self, customer_id: str, *, tenant_id: str | None = None,
    ) -> dict[str, Any] | None:
        async with self.conn() as c, c.cursor() as cur:
            await cur.execute(
                """
                SELECT id, name, region, country, language, sla_tier,
                       contact_methods, contract_state, current_nps,
                       contract_monthly_eur, metadata
                FROM customers WHERE id = %s
                """,
                (customer_id,),
            )
            row = await cur.fetchone()
            if row is None:
                return None
            cols = [d.name for d in (cur.description or [])]
            return dict(zip(cols, row, strict=False))

    async def get_customers_by_ids(
        self, customer_ids: list[str], *, tenant_id: str | None = None,
    ) -> dict[str, dict[str, Any]]:
        if not customer_ids:
            return {}
        async with self.conn() as c, c.cursor() as cur:
            await cur.execute(
                """
                SELECT id, name, region, country, language, sla_tier,
                       contact_methods, contract_state, current_nps,
                       contract_monthly_eur, metadata
                FROM customers WHERE id = ANY(%s)
                """,
                (customer_ids,),
            )
            cols = [d.name for d in (cur.description or [])]
            return {
                row[0]: dict(zip(cols, row, strict=False))
                async for row in cur
            }

    async def list_services(
        self,
        *,
        customer_id: str | None = None,
        device: str | None = None,
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if customer_id is not None:
            clauses.append("customer_id = %s")
            params.append(customer_id)
        if device is not None:
            clauses.append("(%s = ANY(primary_path) OR %s = ANY(backup_path))")
            params.extend([device, device])
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(limit)
        async with self.conn() as c, c.cursor() as cur:
            await cur.execute(
                f"""
                SELECT id, customer_id, service_type, primary_path, backup_path,
                       sla_target_avail, sla_target_latency_ms, current_sla_state,
                       bandwidth_gbps, ingress_device, egress_device, metadata
                FROM services
                {where}
                LIMIT %s
                """,
                params,
            )
            cols = [d.name for d in (cur.description or [])]
            return [
                dict(zip(cols, row, strict=False))
                async for row in cur
            ]

    async def get_service(self, service_id: str) -> dict[str, Any] | None:
        async with self.conn() as c, c.cursor() as cur:
            await cur.execute(
                """
                SELECT id, customer_id, service_type, primary_path, backup_path,
                       sla_target_avail, sla_target_latency_ms, current_sla_state,
                       bandwidth_gbps, ingress_device, egress_device, metadata
                FROM services WHERE id = %s
                """,
                (service_id,),
            )
            row = await cur.fetchone()
            if row is None:
                return None
            cols = [d.name for d in (cur.description or [])]
            return dict(zip(cols, row, strict=False))


_PG: PostgresStore | None = None


def get_pg() -> PostgresStore:
    global _PG
    if _PG is None:
        _PG = PostgresStore()
    return _PG


async def reset_pg() -> None:
    global _PG
    if _PG is not None:
        await _PG.aclose()
    _PG = None


__all__ = ["PgHealth", "PostgresStore", "get_pg", "reset_pg"]
