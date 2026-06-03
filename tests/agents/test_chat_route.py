"""POST /agents/chat — end-to-end acceptance per the Iter 12 brief.

> POST /agents/chat {"prompt": "top 5 paths from edge-par to edge-fra",
>                    "scope_devices": ["PAR-P-01","FRA-P-01"]}
> → 200, response_markdown contains "## Final Verdict" and a per-path table.

We bypass the live LLM (scripted fake) and the live Postgres-backed
ConversationStore (in-memory fake) so the route behaves predictably
without external services.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from src.agents.audit.chain import AuditWriter
from src.agents.llm import LLMResponse
from src.agents.orchestrator.sessions import ConversationMessage, ConversationSession

AUTH_HEADERS = {
    "X-Inter-Service-Key": "local-dev-shared-key",
    "X-Tenant-Id": "00000000-0000-0000-0000-000000000001",
}

_MARKDOWN_PATH_RESPONSE = (
    "## Path Selection\n\n"
    "### Path 1\n"
    "| Hop | Device | Interface |\n"
    "|---|---|---|\n"
    "| 1 | PAR-P-01 | eth0 |\n"
    "| 2 | FRA-P-01 | eth0 |\n\n"
    "## Key Observations\n"
    "- Only one viable path under the scope.\n\n"
    "## Recommendations\n"
    "- Short-term: pin Path 1.\n\n"
    "## Final Verdict\n"
    "Pin Path 1."
)


class _ScriptedLLM:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload
        self.calls: list[dict[str, Any]] = []

    async def complete(self, **kwargs: Any) -> LLMResponse:
        self.calls.append(kwargs)
        return LLMResponse(
            content=json.dumps(self._payload),
            prompt_tokens=10,
            completion_tokens=10,
            model="fake",
            parsed=self._payload,
            finish_reason="stop",
        )


class _FakeStore:
    """In-memory ConversationStore for tests."""

    def __init__(self) -> None:
        self._sessions: dict[UUID, ConversationSession] = {}
        self._by_key: dict[tuple[str, str], UUID] = {}
        self._messages: dict[UUID, list[ConversationMessage]] = {}

    async def get_or_create(
        self,
        *,
        user_id: str,
        scope_devices: list[str],
        tab: str | None = None,
        tenant_id: UUID | None = None,
    ) -> ConversationSession:
        from src.agents.orchestrator.sessions import scope_devices_hash
        sd_hash = scope_devices_hash(scope_devices)
        key = (user_id, sd_hash)
        if key in self._by_key:
            return self._sessions[self._by_key[key]]
        sess_id = uuid.uuid4()
        from datetime import UTC, datetime
        sess = ConversationSession(
            id=sess_id, user_id=user_id, tenant_id=tenant_id,
            scope_devices=list(scope_devices),
            scope_devices_hash=sd_hash, tab=tab,
            created_at=datetime.now(tz=UTC),
            updated_at=datetime.now(tz=UTC),
        )
        self._sessions[sess_id] = sess
        self._by_key[key] = sess_id
        self._messages[sess_id] = []
        return sess

    async def get(self, session_id: UUID) -> ConversationSession | None:
        return self._sessions.get(session_id)

    async def append_message(
        self,
        session_id: UUID,
        *,
        role: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> ConversationMessage:
        from datetime import UTC, datetime
        msg = ConversationMessage(
            role=role, content=content,
            metadata=metadata or {},
            created_at=datetime.now(tz=UTC),
        )
        self._messages.setdefault(session_id, []).append(msg)
        return msg

    async def recent_messages(
        self, session_id: UUID, *, limit: int = 20,
    ) -> list[ConversationMessage]:
        return list(self._messages.get(session_id, []))[-limit:]


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[TestClient, _FakeStore]:
    # Isolated audit chain so the test doesn't write to the global SQLite file.
    writer = AuditWriter(db_path=tmp_path / "audit.db")
    import src.agents.llm.loop as _loop_module
    monkeypatch.setattr(_loop_module, "get_writer", lambda: writer)
    import src.agents._base_agent as _base
    monkeypatch.setattr(_base, "get_writer", lambda: writer)
    import src.agents.orchestrator.dispatcher as _disp
    monkeypatch.setattr(_disp, "get_writer", lambda: writer)

    # Fake LLM that always returns the path-agent payload (the test
    # always classifies to `path`).
    fake_llm = _ScriptedLLM({
        "tool_calls": [],
        "final_output": {
            "src": "PAR-P-01",
            "dst": "FRA-P-01",
            "routing_mode": "isis",
            "max_paths": 5,
            "hostname_corrections": [],
            "paths": [
                {
                    "rank": 1,
                    "hops": [
                        {"device": "PAR-P-01", "interface": "eth0"},
                        {"device": "FRA-P-01", "interface": "eth0"},
                    ],
                    "latency_ms": 1.5,
                    "available_capacity_gbps": 4.0,
                    "reliability_pct": 99.95,
                    "total_downtime_min_180d": 60,
                    "bottlenecks": [],
                    "recommendation": "Primary",
                    "rationale": "Top-ranked path on ISIS with headroom.",
                }
            ],
            "confidence": "HIGH",
            "markdown_response": _MARKDOWN_PATH_RESPONSE,
        },
    })
    monkeypatch.setattr("src.agents.llm.loop.get_client", lambda: fake_llm)

    # In-memory session store.
    fake_store = _FakeStore()

    def _get_store() -> _FakeStore:
        return fake_store

    monkeypatch.setattr(
        "src.agents.routes.chat.get_conversation_store", _get_store,
    )

    # Ensure agent registry has the new specialists; rebuild via bootstrap.
    from src.agents.orchestrator import reset_bus, reset_registry
    reset_registry()
    reset_bus()
    from src.agents import bootstrap_agents
    bootstrap_agents()

    # Build a minimal FastAPI app that mounts only the chat router so
    # the TestClient doesn't run the full agents lifespan (which would
    # spawn long-lived scheduler tasks bound to a single event loop).
    from src.agents.routes.chat import router as chat_router
    from src.common.app_factory import create_app
    app = create_app(
        process_name="agents-test",
        title="agents-test",
    )
    app.include_router(chat_router)
    return TestClient(app, headers=AUTH_HEADERS), fake_store


@pytest.mark.fast
def test_chat_route_returns_path_agent_markdown_and_resumes_session(
    client: tuple[TestClient, _FakeStore],
) -> None:  # noqa: PLR0915 — single-test on purpose; see docstring

    """Combined acceptance test: first POST routes to PathAgent and
    returns NetoAI-shape Markdown; the follow-up POST resumes the same
    session (D4) when `session_id` is passed back and `scope_devices` is
    left empty.

    Combined into one test on purpose: TestClient binds asyncio
    primitives (`AuditWriter._lock`) to the loop it spins up on first
    use, and reopening the client across tests strands those primitives
    on a closed loop. One TestClient + sequential POSTs avoids the
    cross-loop hazard while still exercising the resume path.
    """
    tc, _store = client
    # TestClient as a context manager shares one event loop across
    # requests so AuditWriter's asyncio.Lock + httpx clients aren't
    # stranded on a closed loop between POSTs.
    with tc:
        first = tc.post(
            "/agents/chat",
            json={
                "prompt": "top 5 paths from edge-par to edge-fra",
                "scope_devices": ["PAR-P-01", "FRA-P-01"],
            },
        )
        assert first.status_code == 200, first.text
        body = first.json()
        assert body["intent"] == "path"
        assert body["specialist"] == "PathAgent"
        md = body["response_markdown"]
        assert "## Final Verdict" in md
        assert "### Path 1" in md
        assert "| Hop |" in md or "| Device |" in md
        session_id = body["session_id"]
        assert isinstance(session_id, str)

        follow_up = tc.post(
            "/agents/chat",
            json={
                "prompt": "now consider 10% degradation",
                "scope_devices": [],
                "session_id": session_id,
            },
        )
        assert follow_up.status_code == 200, follow_up.text
        body2 = follow_up.json()
        assert body2["session_id"] == session_id  # same session resumed
