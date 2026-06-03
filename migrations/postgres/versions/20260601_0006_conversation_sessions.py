"""conversation_sessions + conversation_messages (Iter 12 D4)

Revision ID: 0006_conversation_sessions
Revises: 0005_raw_telemetry_partitioned
Create Date: 2026-06-01

Per `docs_netgraph/Neto Ai_Demo/netoai_parity_gaps.md` D4 + the Iter 12
brief (Side D). Persists chat-pane sessions so follow-up prompts like
"now consider 10% degradation" hit the same scope_devices.

Key = (user_id, scope_devices_hash). The hash is computed app-side so
clients with the same scope-device list resume the same session
regardless of element order. Stored as scope_devices_hash sha256 hex
text + scope_devices JSONB for inspection.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_conversation_sessions"
down_revision: str | None = "0005_raw_telemetry_partitioned"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "conversation_sessions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("user_id", sa.Text, nullable=False),
        sa.Column("scope_devices", postgresql.JSONB, nullable=False),
        sa.Column("scope_devices_hash", sa.Text, nullable=False),
        sa.Column("tab", sa.Text, nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "user_id",
            "scope_devices_hash",
            name="uq_session_user_scope",
        ),
    )
    op.create_index(
        "idx_session_user_updated",
        "conversation_sessions",
        ["user_id", sa.text("updated_at DESC")],
    )

    op.create_table(
        "conversation_messages",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column(
            "session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("conversation_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.Text, nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("metadata", postgresql.JSONB, nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_check_constraint(
        "ck_messages_role",
        "conversation_messages",
        "role IN ('user', 'assistant', 'tool', 'system')",
    )
    op.create_index(
        "idx_messages_session_created",
        "conversation_messages",
        ["session_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("idx_messages_session_created", table_name="conversation_messages")
    op.drop_constraint(
        "ck_messages_role", "conversation_messages", type_="check"
    )
    op.drop_table("conversation_messages")
    op.drop_index("idx_session_user_updated", table_name="conversation_sessions")
    op.drop_table("conversation_sessions")
