"""noc_ops_summary background-mode aggregate (Iter 12 D9)

Revision ID: 0007_noc_ops_summary
Revises: 0006_conversation_sessions
Create Date: 2026-06-01

Per `docs_netgraph/Neto Ai_Demo/netoai_parity_gaps.md` D9 + the Iter 12
brief. Holds rolling aggregates the `agent_dashboard_writer` produces on
every `tick.5min` event so the Operator UI Health tab can subscribe to
a single row instead of fanning out per-agent reads.

One row per (tenant_id, agent_class). The writer upserts on each tick.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_noc_ops_summary"
down_revision: str | None = "0006_conversation_sessions"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "noc_ops_summary",
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent_class", sa.Text, nullable=False),
        sa.Column(
            "runs_last_5min", sa.Integer, nullable=False, server_default="0",
        ),
        sa.Column(
            "errors_last_5min", sa.Integer, nullable=False, server_default="0",
        ),
        sa.Column(
            "avg_runtime_sec",
            sa.Float,
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "active_situations", sa.Integer, nullable=False, server_default="0",
        ),
        sa.Column(
            "csat_score_avg",
            sa.Float,
            nullable=True,
        ),
        sa.Column("trending_topics", postgresql.JSONB, nullable=True),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint(
            "tenant_id", "agent_class", name="pk_noc_ops_summary",
        ),
    )


def downgrade() -> None:
    op.drop_table("noc_ops_summary")
