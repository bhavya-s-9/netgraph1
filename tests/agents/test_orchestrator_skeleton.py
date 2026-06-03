"""Iter 6.0 orchestrator skeleton tests.

Covers `src/agents/orchestrator/{bus,agent_base,dispatcher,registry}.py`.
No LLM calls — tests use stub agents that complete instantly or raise on
demand. The audit chain is real (SQLite WAL) but isolated to a per-test
tmp_audit_db.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from src.agents.audit.chain import AuditWriter
from src.agents.orchestrator import (
    Agent,
    AgentRegistry,
    AgentResult,
    AgentResultStatus,
    AgentState,
    BusEvent,
    EventBus,
    dispatch,
)


# ---- helpers ----------------------------------------------------------


def _isolated_writer(tmp_path: Path) -> AuditWriter:
    return AuditWriter(db_path=tmp_path / "audit.db")


class _StubOkAgent(Agent):
    name = "stub_ok"
    topics = ("test.ok",)
    run_timeout_sec = 5

    async def run(self, state: AgentState) -> AgentResult:
        return AgentResult.ok(
            summary={"scope_seen": list(state.scope_devices)},
            structured_output={"echo": state.trigger_payload},
            markdown_response="# Final Verdict\n\nstub",
            confidence="HIGH",
        )


class _StubSlowAgent(Agent):
    name = "stub_slow"
    topics = ("test.slow",)
    run_timeout_sec = 1  # short — we'll sleep longer to provoke a timeout

    async def run(self, state: AgentState) -> AgentResult:
        await asyncio.sleep(10)
        return AgentResult.ok()


class _StubFailAgent(Agent):
    name = "stub_fail"
    topics = ("test.fail",)
    run_timeout_sec = 5
    escalate_on_error = True

    async def run(self, state: AgentState) -> AgentResult:
        raise RuntimeError("intentional failure")


# ---- agent_base -------------------------------------------------------


@pytest.mark.fast
def test_agent_subclass_must_set_name_and_topics() -> None:
    with pytest.raises(TypeError, match="must set `name`"):
        class _Nameless(Agent):  # noqa: N801
            topics = ("x",)

            async def run(self, state: AgentState) -> AgentResult:
                return AgentResult.ok()

    with pytest.raises(TypeError, match="must declare at least one topic"):
        class _TopicLess(Agent):  # noqa: N801
            name = "missing_topics"

            async def run(self, state: AgentState) -> AgentResult:
                return AgentResult.ok()


@pytest.mark.fast
def test_agent_result_factories() -> None:
    ok = AgentResult.ok(summary={"x": 1}, confidence="MEDIUM")
    assert ok.status is AgentResultStatus.OK
    assert ok.summary == {"x": 1}
    assert ok.confidence == "MEDIUM"

    t = AgentResult.timeout(after_sec=3.0)
    assert t.status is AgentResultStatus.TIMEOUT
    assert t.duration_sec == 3.0

    e = AgentResult.failure(ValueError("boom"))
    assert e.status is AgentResultStatus.ERROR
    assert "boom" in (e.error or "")


# ---- bus --------------------------------------------------------------


@pytest.mark.fast
async def test_bus_publish_delivers_to_subscriber(tmp_path: Path) -> None:
    bus = EventBus(audit_writer=_isolated_writer(tmp_path))
    received: list[BusEvent] = []

    async def handler(event: BusEvent) -> None:
        received.append(event)

    bus.subscribe("topic.a", handler)
    await bus.start()
    try:
        await bus.publish("topic.a", {"hello": "world"})
        await asyncio.sleep(0.05)
        assert len(received) == 1
        assert received[0].payload == {"hello": "world"}
    finally:
        await bus.stop()


@pytest.mark.fast
async def test_bus_overflow_drops_oldest_and_records_audit(tmp_path: Path) -> None:
    writer = _isolated_writer(tmp_path)
    bus = EventBus(audit_writer=writer)

    block = asyncio.Event()

    async def slow_handler(event: BusEvent) -> None:
        await block.wait()

    bus.subscribe("flood", slow_handler, queue_size=2)
    await bus.start()
    try:
        # Publish 4 — first one is in-flight inside slow_handler, two more
        # sit in queue (size=2), so the 4th forces eviction of the queue's
        # head (the 2nd published event).
        for i in range(4):
            await bus.publish("flood", {"i": i})
        await asyncio.sleep(0.05)
        # Drain audit and confirm an EVENT_DROPPED row landed for "flood".
        import sqlite3
        with sqlite3.connect(str(writer._db_path)) as conn:
            rows = conn.execute(
                "SELECT event_type, payload FROM audit_chain WHERE event_type = 'EVENT_DROPPED'"
            ).fetchall()
        assert rows, "expected at least one EVENT_DROPPED audit row"
    finally:
        block.set()
        await bus.stop()


@pytest.mark.fast
async def test_bus_handler_exception_does_not_kill_reader(tmp_path: Path) -> None:
    bus = EventBus(audit_writer=_isolated_writer(tmp_path))
    seen: list[int] = []

    async def flaky(event: BusEvent) -> None:
        if event.payload.get("die"):
            raise RuntimeError("nope")
        seen.append(int(event.payload["i"]))

    bus.subscribe("flaky", flaky)
    await bus.start()
    try:
        await bus.publish("flaky", {"i": 1})
        await bus.publish("flaky", {"die": True})
        await bus.publish("flaky", {"i": 2})
        await asyncio.sleep(0.05)
        assert seen == [1, 2]
    finally:
        await bus.stop()


# ---- dispatcher -------------------------------------------------------


@pytest.mark.fast
async def test_dispatch_ok_writes_started_and_completed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    writer = _isolated_writer(tmp_path)
    monkeypatch.setattr("src.agents.orchestrator.dispatcher.get_writer", lambda: writer)

    agent = _StubOkAgent()
    event = BusEvent(topic="test.ok", payload={"scope_devices": ["edge-par", "edge-lon"]})
    result = await dispatch(agent, event)

    assert result.status is AgentResultStatus.OK
    assert result.summary == {"scope_seen": ["edge-par", "edge-lon"]}
    assert result.markdown_response and "Final Verdict" in result.markdown_response

    import sqlite3
    with sqlite3.connect(str(writer._db_path)) as conn:
        types = [
            r[0] for r in conn.execute(
                "SELECT event_type FROM audit_chain ORDER BY seq"
            ).fetchall()
        ]
    assert types == ["AGENT_STARTED", "AGENT_COMPLETED"]


@pytest.mark.fast
async def test_dispatch_d5_extracts_scope_from_device_shorthand(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    writer = _isolated_writer(tmp_path)
    monkeypatch.setattr("src.agents.orchestrator.dispatcher.get_writer", lambda: writer)

    agent = _StubOkAgent()
    event = BusEvent(topic="test.ok", payload={"device": "core-fra"})
    result = await dispatch(agent, event)

    assert result.summary == {"scope_seen": ["core-fra"]}


@pytest.mark.fast
async def test_dispatch_timeout_records_audit_and_optionally_escalates(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    writer = _isolated_writer(tmp_path)
    monkeypatch.setattr("src.agents.orchestrator.dispatcher.get_writer", lambda: writer)

    agent = _StubSlowAgent()
    event = BusEvent(topic="test.slow", payload={"situation_id": "sit-999"})
    result = await dispatch(agent, event)
    assert result.status is AgentResultStatus.TIMEOUT
    assert result.duration_sec is not None and result.duration_sec >= 1.0

    import sqlite3
    with sqlite3.connect(str(writer._db_path)) as conn:
        types = [
            r[0] for r in conn.execute(
                "SELECT event_type FROM audit_chain ORDER BY seq"
            ).fetchall()
        ]
    # stub_slow does not escalate_on_error so no SITUATION_ESCALATED.
    assert types == ["AGENT_STARTED", "AGENT_TIMEOUT"]


@pytest.mark.fast
async def test_dispatch_failure_records_audit_and_escalates(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    writer = _isolated_writer(tmp_path)
    monkeypatch.setattr("src.agents.orchestrator.dispatcher.get_writer", lambda: writer)

    agent = _StubFailAgent()
    event = BusEvent(topic="test.fail", payload={"situation_id": "sit-1"})
    result = await dispatch(agent, event)
    assert result.status is AgentResultStatus.ERROR
    assert "intentional failure" in (result.error or "")

    import sqlite3
    with sqlite3.connect(str(writer._db_path)) as conn:
        types = [
            r[0] for r in conn.execute(
                "SELECT event_type FROM audit_chain ORDER BY seq"
            ).fetchall()
        ]
    assert types == ["AGENT_STARTED", "AGENT_FAILED", "SITUATION_ESCALATED"]


# ---- registry ---------------------------------------------------------


@pytest.mark.fast
async def test_registry_wires_topic_to_dispatch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    writer = _isolated_writer(tmp_path)
    monkeypatch.setattr("src.agents.orchestrator.dispatcher.get_writer", lambda: writer)
    bus = EventBus(audit_writer=writer)
    reg = AgentRegistry(bus=bus)

    agent = _StubOkAgent()
    reg.register(agent)
    await reg.start()
    try:
        await bus.publish("test.ok", {"device": "edge-par"})
        await asyncio.sleep(0.1)
    finally:
        await reg.stop()

    import sqlite3
    with sqlite3.connect(str(writer._db_path)) as conn:
        rows = conn.execute(
            "SELECT event_type, agent FROM audit_chain WHERE agent = 'stub_ok' ORDER BY seq"
        ).fetchall()
    types = [r[0] for r in rows]
    assert types == ["AGENT_STARTED", "AGENT_COMPLETED"]


@pytest.mark.fast
def test_registry_rejects_duplicate_name() -> None:
    bus = EventBus()
    reg = AgentRegistry(bus=bus)
    reg.register(_StubOkAgent())
    with pytest.raises(ValueError, match="already registered"):
        reg.register(_StubOkAgent())


@pytest.mark.fast
def test_registry_names_sorted() -> None:
    bus = EventBus()
    reg = AgentRegistry(bus=bus)
    reg.register(_StubFailAgent())
    reg.register(_StubOkAgent())
    assert reg.names() == ["stub_fail", "stub_ok"]
