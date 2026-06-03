"""D4 ConversationSession tests.

Postgres-dependent. The store itself is a thin SQL adapter so we cover:
  - scope_devices_hash determinism
  - upsert key (user_id + scope_devices_hash) — order-independent
  - append_message round trip
  - recent_messages chronological order

Skipped automatically when Postgres is unreachable so the broader fast
suite stays green on partial envs.
"""

from __future__ import annotations

from typing import AsyncIterator

import pytest

from src.agents.orchestrator.sessions import (
    get_conversation_store,
    reset_conversation_store,
    scope_devices_hash,
)
from src.twin.store.postgres_client import get_pg, reset_pg


@pytest.mark.fast
def test_scope_devices_hash_is_order_independent() -> None:
    assert scope_devices_hash(["A", "B"]) == scope_devices_hash(["B", "A"])
    assert scope_devices_hash(["A", "B"]) != scope_devices_hash(["A", "C"])
    assert scope_devices_hash([]) == scope_devices_hash([""])


@pytest.fixture
async def pg_session_store() -> AsyncIterator[None]:
    await reset_pg()
    reset_conversation_store()
    pg = get_pg()
    health = await pg.health()
    if not health.reachable:
        pytest.skip(f"postgres unreachable: {health.error}")
    # Clean any prior state for the test user.
    async with pg.conn() as conn, conn.cursor() as cur:
        await cur.execute(
            "DELETE FROM conversation_sessions WHERE user_id = %s",
            ("pytest-iter12",),
        )
        await conn.commit()
    yield
    async with pg.conn() as conn, conn.cursor() as cur:
        await cur.execute(
            "DELETE FROM conversation_sessions WHERE user_id = %s",
            ("pytest-iter12",),
        )
        await conn.commit()
    reset_conversation_store()
    await reset_pg()


@pytest.mark.fast
async def test_session_upsert_then_resume(pg_session_store: None) -> None:
    store = get_conversation_store()
    s1 = await store.get_or_create(
        user_id="pytest-iter12", scope_devices=["PAR-P-01", "FRA-P-01"],
    )
    s2 = await store.get_or_create(
        user_id="pytest-iter12", scope_devices=["FRA-P-01", "PAR-P-01"],
    )
    assert s1.id == s2.id  # same session even with order flipped
    assert s1.scope_devices_hash == s2.scope_devices_hash


@pytest.mark.fast
async def test_message_round_trip(pg_session_store: None) -> None:
    store = get_conversation_store()
    sess = await store.get_or_create(
        user_id="pytest-iter12", scope_devices=["A", "B"],
    )
    await store.append_message(sess.id, role="user", content="top 5 paths")
    await store.append_message(
        sess.id, role="assistant", content="## Final Verdict\npinned",
    )
    msgs = await store.recent_messages(sess.id, limit=10)
    assert [m.role for m in msgs] == ["user", "assistant"]
    assert msgs[0].content == "top 5 paths"
    assert msgs[1].content.startswith("## Final Verdict")
