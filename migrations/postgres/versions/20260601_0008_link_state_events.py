"""link_state_events — durable interface up/down log for A2/A4 rollups.

Revision ID: 0008_link_state_events
Revises: 0007_noc_ops_summary
Create Date: 2026-06-01

Iter 10 A2 + A4 follow-up. Records every `interface_down` /
`interface_up` (or `link_down` / `link_up`) alarm the ingest pipeline
processes so the link-metrics refresh job can compute:

  - `interface_downtime_seconds_30d`  (A2 — 30-day window)
  - `interface_downtime_seconds_180d` (A2 — 180-day window)
  - `reliability_3m_pct`              (A4 — 90-day uptime ratio)

Schema choice: a single non-partitioned table (event volume is tiny —
a handful of transitions per interface per quarter even on a flapping
backbone), retention 365 days enforced by an off-line prune job (NOT
in this migration). Indexed by (device, interface, transition_at) so
the rollup queries scan one prefix per link.

Revision-numbering note: this migration originally landed as
``0006_link_state_events`` alongside Side D's
``0006_conversation_sessions``. Both chained from 0005 → Alembic forked.
Renumbered to 0008 + reparented onto 0007_noc_ops_summary so the
upgrade graph stays linear.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "0008_link_state_events"
down_revision: str | None = "0007_noc_ops_summary"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "link_state_events",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("device", sa.Text, nullable=False),
        sa.Column("interface", sa.Text, nullable=False),
        sa.Column(
            "transition",
            sa.Text, nullable=False,
        ),
        sa.Column("transition_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("alarm_id", sa.Text),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.CheckConstraint(
            "transition IN ('down','up')", name="link_state_events_transition_chk",
        ),
    )
    # Most queries are `WHERE device = ? AND interface = ? AND
    # transition_at > now() - interval '180 days'` — the index orders
    # by transition_at DESC inside each (device, interface) prefix so
    # the planner does a single index range scan.
    op.create_index(
        "idx_link_state_device_iface_time",
        "link_state_events",
        ["device", "interface", sa.text("transition_at DESC")],
    )
    op.create_index(
        "idx_link_state_transition_at",
        "link_state_events",
        ["transition_at"],
    )


def downgrade() -> None:
    op.drop_index("idx_link_state_transition_at", table_name="link_state_events")
    op.drop_index(
        "idx_link_state_device_iface_time", table_name="link_state_events",
    )
    op.drop_table("link_state_events")
