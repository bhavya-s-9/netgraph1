"""DealWorkspace + scope inheritance.

Round-5: `DealWorkspace(customer="Auralis Bank", region="EU")` means every
prompt entering the orchestrator implicitly carries `customer=Auralis Bank`
into routing. The user shouldn't have to repeat "for Auralis" every turn.

In v2 workspaces live in-memory keyed by workspace_id; v3 swap is Postgres.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


@dataclass
class DealWorkspace:
    workspace_id: str
    title: str
    scope: dict[str, Any] = field(default_factory=dict)
    history: list[dict[str, Any]] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    tenant_id: str = "default"

    def merge_scope(self, prompt_scope: dict[str, Any] | None) -> dict[str, Any]:
        """Workspace-wide scope wins as the default; per-prompt overrides."""
        out = dict(self.scope)
        if prompt_scope:
            out.update(prompt_scope)
        return out

    def append_turn(self, role: str, content: str, agent: str | None = None) -> None:
        self.history.append(
            {
                "role": role,
                "content": content,
                "agent": agent,
                "at": datetime.now(UTC).isoformat(),
            }
        )


@dataclass
class WorkspaceStore:
    _by_id: dict[tuple[str, str], DealWorkspace] = field(default_factory=dict)
    _per_tenant_counter: dict[str, int] = field(default_factory=dict)

    def create(
        self,
        title: str,
        scope: dict[str, Any] | None = None,
        *,
        tenant_id: str = "default",
    ) -> DealWorkspace:
        # Audit #15: ID embeds the tenant so two tenants can't accidentally
        # share `ws-0001`. Counter is per-tenant.
        n = self._per_tenant_counter.get(tenant_id, 0) + 1
        self._per_tenant_counter[tenant_id] = n
        ws_id = f"ws-{tenant_id}-{n:04d}"
        ws = DealWorkspace(
            workspace_id=ws_id, title=title, scope=scope or {}, tenant_id=tenant_id,
        )
        self._by_id[(tenant_id, ws_id)] = ws
        return ws

    def get(
        self, workspace_id: str, *, tenant_id: str = "default"
    ) -> DealWorkspace | None:
        return self._by_id.get((tenant_id, workspace_id))

    def list(self, *, tenant_id: str = "default") -> list[DealWorkspace]:
        return [
            ws for (t, _), ws in self._by_id.items() if t == tenant_id
        ]

    def reset(self) -> None:
        self._by_id.clear()
        self._per_tenant_counter.clear()


_STORE = WorkspaceStore()


def store() -> WorkspaceStore:
    return _STORE
