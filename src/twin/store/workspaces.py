"""DealWorkspace — persistent multi-contributor multi-week conversations.

In-memory store for v2 demo; Postgres-backed in v3.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

WorkspaceStatus = Literal[
    "draft", "in_review", "approved", "sent", "won", "lost"
]


@dataclass(slots=True)
class AuditEntry:
    actor: str
    action: str
    timestamp: datetime
    diff: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class DealWorkspace:
    id: str
    name: str
    customer_id: str
    status: WorkspaceStatus
    created_by: str
    created_at: datetime
    contributors: list[str] = field(default_factory=list)
    conversation_thread_ids: list[str] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)  # quote_id + feasibility_run_id refs
    audit_log: list[AuditEntry] = field(default_factory=list)
    version: int = 1


_STORE: dict[str, DealWorkspace] = {}


def create(
    workspace_id: str, name: str, customer_id: str, created_by: str
) -> DealWorkspace:
    if workspace_id in _STORE:
        raise ValueError(f"workspace already exists: {workspace_id!r}")
    ws = DealWorkspace(
        id=workspace_id,
        name=name,
        customer_id=customer_id,
        status="draft",
        created_by=created_by,
        created_at=datetime.utcnow(),
        contributors=[created_by],
    )
    ws.audit_log.append(AuditEntry(created_by, "created", datetime.utcnow()))
    _STORE[workspace_id] = ws
    return ws


def get(workspace_id: str) -> DealWorkspace:
    return _STORE[workspace_id]


def add_contributor(workspace_id: str, actor: str, new_contributor: str) -> None:
    ws = _STORE[workspace_id]
    if new_contributor not in ws.contributors:
        ws.contributors.append(new_contributor)
        ws.audit_log.append(
            AuditEntry(actor, "add_contributor", datetime.utcnow(),
                       diff={"new_contributor": new_contributor})
        )
        ws.version += 1


def attach_artifact(workspace_id: str, actor: str, artifact_ref: str) -> None:
    ws = _STORE[workspace_id]
    ws.artifacts.append(artifact_ref)
    ws.audit_log.append(
        AuditEntry(actor, "attach_artifact", datetime.utcnow(),
                   diff={"artifact": artifact_ref})
    )
    ws.version += 1


def set_status(workspace_id: str, actor: str, status: WorkspaceStatus) -> None:
    ws = _STORE[workspace_id]
    old = ws.status
    ws.status = status
    ws.audit_log.append(
        AuditEntry(actor, "set_status", datetime.utcnow(),
                   diff={"from": old, "to": status})
    )
    ws.version += 1


def list_for_customer(customer_id: str) -> tuple[DealWorkspace, ...]:
    return tuple(w for w in _STORE.values() if w.customer_id == customer_id)


def reset_store() -> None:
    """Clear in-memory store. For tests only."""
    _STORE.clear()


__all__ = [
    "AuditEntry",
    "DealWorkspace",
    "WorkspaceStatus",
    "add_contributor",
    "attach_artifact",
    "create",
    "get",
    "list_for_customer",
    "reset_store",
    "set_status",
]
