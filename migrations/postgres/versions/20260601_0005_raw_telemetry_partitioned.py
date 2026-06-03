"""raw_telemetry partitioned table + daily roll helper (Iter 4 deep-gap C).

Revision ID: 0005_raw_telemetry_partitioned
Revises: 0004_wiki_and_rag_embeddings
Create Date: 2026-06-01

Per `docs_netgraph/04-data_model.md` § raw_telemetry — daily-partitioned
counter / metric stream with 30-day retention. The in-memory deque in
`src/ingest/store.py` was the Iter 3 placeholder; this migration creates
the durable surface so `INGEST_TELEMETRY_BACKEND=postgres` can swap to
PG without further schema work.

Partitions are managed by a PL/pgSQL helper rather than a fixed list so
the historian can call `SELECT ensure_raw_telemetry_partition($1)` lazily
right before an insert. That avoids both:

  - the cron-job dependency a hardcoded set would create, and
  - the foot-gun of an insert failing on a sample whose recorded_at
    rolls into a not-yet-created partition.

A 30-day past + 1-day future window is seeded at migration time so an
empty database can accept inserts immediately. Retention pruning is a
separate concern (see ops runbook) — we do NOT drop partitions here.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from alembic import op


revision: str = "0005_raw_telemetry_partitioned"
down_revision: str | None = "0004_wiki_and_rag_embeddings"
branch_labels: str | None = None
depends_on: str | None = None


# Seed window — covers the synthetic 15-day historian backfill the Twin
# bootstrap path posts (src/twin/historian.py:DEFAULT_DAYS = 15) with
# headroom for clock drift + late-arriving samples.
SEED_DAYS_PAST: int = 30
SEED_DAYS_FUTURE: int = 1


def upgrade() -> None:
    # Parent table — partitioned by recorded_at RANGE per
    # docs_netgraph/04-data_model.md.
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS raw_telemetry (
            device        TEXT NOT NULL,
            metric_name   TEXT NOT NULL,
            metric_value  DOUBLE PRECISION,
            recorded_at   TIMESTAMPTZ NOT NULL,
            labels        JSONB,
            tenant_id     UUID NOT NULL,
            PRIMARY KEY (device, metric_name, recorded_at)
        ) PARTITION BY RANGE (recorded_at)
        """
    )

    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_telemetry_device_time
            ON raw_telemetry (device, recorded_at DESC)
        """
    )

    # PL/pgSQL helper — idempotent. Caller passes a UTC date; we CREATE
    # the day's partition if it doesn't already exist. Partition names
    # follow `raw_telemetry_YYYYMMDD` for predictability.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION ensure_raw_telemetry_partition(d DATE)
        RETURNS TEXT
        LANGUAGE plpgsql
        AS $func$
        DECLARE
            part_name TEXT;
            start_ts  TIMESTAMPTZ;
            end_ts    TIMESTAMPTZ;
        BEGIN
            part_name := format('raw_telemetry_%s', to_char(d, 'YYYYMMDD'));
            start_ts  := d::TIMESTAMPTZ;
            end_ts    := (d + INTERVAL '1 day')::TIMESTAMPTZ;
            EXECUTE format(
                'CREATE TABLE IF NOT EXISTS %I '
                'PARTITION OF raw_telemetry '
                'FOR VALUES FROM (%L) TO (%L)',
                part_name, start_ts, end_ts
            );
            RETURN part_name;
        END;
        $func$
        """
    )

    # Seed today + past N + future M days so empty databases can accept
    # inserts immediately. Uses the helper above for consistency.
    today = datetime.now(tz=UTC).date()
    for offset in range(-SEED_DAYS_PAST, SEED_DAYS_FUTURE + 1):
        d = today + timedelta(days=offset)
        op.execute(
            f"SELECT ensure_raw_telemetry_partition(DATE '{d.isoformat()}')"
        )


def downgrade() -> None:
    # Dropping the parent cascades to every daily partition.
    op.execute("DROP FUNCTION IF EXISTS ensure_raw_telemetry_partition(DATE)")
    op.execute("DROP TABLE IF EXISTS raw_telemetry CASCADE")
