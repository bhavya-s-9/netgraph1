"""GIN indexes on services.primary_path + backup_path for device-contains queries.

Revision ID: 0009_services_path_gin_index
Revises: 0008_link_state_events
Create Date: 2026-06-02

The `primary_path` and `backup_path` columns on `services` are
`TEXT[]` (Postgres ARRAY). The SellableBandwidthAgent + capacity
rollup jobs query "all services that traverse device X":

    SELECT * FROM services WHERE %s = ANY(primary_path)

A sequential scan over thousands of services rows re-reads every
ARRAY on every lookup. GIN indexes on array columns turn those
`= ANY(col)` queries into index-only lookups via the GIN
`array_ops` operator class.

Why GIN not GiST: the containment operator used here is `= ANY(col)`
which maps to `@>` / array_ops; GIN is the recommended index type for
this workload (PostgreSQL docs §11.9). GiST supports the same
operators but has slower exact-equality lookup and larger on-disk size
for text arrays.
"""
from __future__ import annotations

from alembic import op

revision: str = "0009_services_path_gin_index"
down_revision: str | None = "0008_link_state_events"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # CONCURRENTLY not available inside a transaction block; Alembic runs
    # each migration in a transaction by default, so we use plain CREATE
    # INDEX. The services table is small (< 10k rows in production) and
    # this migration runs during a maintenance window.
    op.create_index(
        "idx_services_primary_path_gin",
        "services",
        ["primary_path"],
        postgresql_using="gin",
    )
    op.create_index(
        "idx_services_backup_path_gin",
        "services",
        ["backup_path"],
        postgresql_using="gin",
    )


def downgrade() -> None:
    op.drop_index("idx_services_backup_path_gin", table_name="services")
    op.drop_index("idx_services_primary_path_gin", table_name="services")
