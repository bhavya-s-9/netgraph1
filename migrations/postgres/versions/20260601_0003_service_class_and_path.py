"""service_class + sensitivity_profile + service_path on services (A5 + A6)

Revision ID: 0003_service_class_and_path
Revises: 0002_topology_bss
Create Date: 2026-06-01

Iter 6 NetoAI-parity cheap fold-in (Decision 2 / parity gaps A5 + A6).

A5 — service_class taxonomy: per `data/service_classes.yaml` + the
canonical doc at `docs_netgraph/01-service_classes.md` (7 classes:
CDN, 5G_BACKHAUL, MPLS_L3VPN, INTERNET_TRANSIT, IOT_TELEMETRY,
ENTERPRISE_DIA, BROADCAST_VIDEO). Cited to RFC 4594, 3GPP TS 23.501
§ 5.7, ITU-T Y.1541, SMPTE ST 2110, RFC 7228.

A6 — service_path: ordered list of interfaces the service traverses.
The existing `primary_path` column already carries the device list
(per `docs_netgraph/04-data_model.md`); this migration adds the
**interface-level** path so per-hop downtime + capacity headroom
queries the Iter 10 sellable-bandwidth solver needs work.

`service_class` is nullable so existing rows (pre-A5 sim runs) stay
valid; the BSS generator backfills on next topology rebuild
(Iter 6.4 wiring).
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_service_class_and_path"
down_revision: str | None = "0002_topology_bss"
branch_labels: str | None = None
depends_on: str | None = None


# Mirror of `data/service_classes.yaml: classes` — kept here as a CHECK
# constraint so a stale or malformed YAML can't poison the table. If a
# new class is added to the YAML, this list must be extended in a
# subsequent migration.
SERVICE_CLASS_VALUES: tuple[str, ...] = (
    "CDN",
    "5G_BACKHAUL",
    "MPLS_L3VPN",
    "INTERNET_TRANSIT",
    "IOT_TELEMETRY",
    "ENTERPRISE_DIA",
    "BROADCAST_VIDEO",
)


def upgrade() -> None:
    op.add_column(
        "services",
        sa.Column("service_class", sa.Text, nullable=True),
    )
    op.add_column(
        "services",
        sa.Column("sensitivity_profile", postgresql.JSONB, nullable=True),
    )
    # A6 — interface-level path. `primary_path` (already present) carries
    # the device list; this carries the parallel interface list so per-hop
    # capacity / downtime joins work for the Iter 10 sellable-bandwidth
    # solver. NULL allowed for back-compat; BSS generator backfills.
    op.add_column(
        "services",
        sa.Column(
            "service_path",
            postgresql.ARRAY(sa.Text),
            nullable=True,
        ),
    )
    # CHECK constraint enforcing the enum at the column level. Use IN()
    # rather than a Postgres ENUM type so a future class addition needs
    # only a CHECK swap, not an ALTER TYPE saga.
    enum_csv = ", ".join(f"'{v}'" for v in SERVICE_CLASS_VALUES)
    op.create_check_constraint(
        "ck_services_service_class",
        "services",
        f"service_class IS NULL OR service_class IN ({enum_csv})",
    )
    op.create_index(
        "idx_services_class",
        "services",
        ["service_class"],
    )


def downgrade() -> None:
    op.drop_index("idx_services_class", table_name="services")
    op.drop_constraint("ck_services_service_class", "services", type_="check")
    op.drop_column("services", "service_path")
    op.drop_column("services", "sensitivity_profile")
    op.drop_column("services", "service_class")
