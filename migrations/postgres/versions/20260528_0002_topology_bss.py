"""topology + bss tables (devices, sites, links, customers, services, topology_versions)

Revision ID: 0002_topology_bss
Revises: 0001_initial
Create Date: 2026-05-28

Per `docs_netgraph/04-data_model.md` + `04-schema_addenda.md`. Tables are
Sim's flat mirror; Neo4j carries the live graph.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_topology_bss"
down_revision: str | None = "0001_initial"
branch_labels: str | None = None
depends_on: str | None = None

DEFAULT_TENANT_ID = "00000000-0000-0000-0000-000000000001"


def upgrade() -> None:
    op.create_table(
        "sites",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("name", sa.Text),
        sa.Column("city", sa.Text),
        sa.Column("country", sa.Text),
        sa.Column("region", sa.Text),
        sa.Column("latitude", sa.Double),
        sa.Column("longitude", sa.Double),
        sa.Column("weather_zone", sa.Text),
        sa.Column("coverage_class", sa.Text),
        sa.Column("tier", sa.Text),
        sa.Column("timezone", sa.Text),
    )

    op.create_table(
        "devices",
        sa.Column("hostname", sa.Text, primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id"),
            nullable=False,
            server_default=sa.text(f"'{DEFAULT_TENANT_ID}'::uuid"),
        ),
        sa.Column("site", sa.Text, sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("region", sa.Text, nullable=False),
        sa.Column("vendor", sa.Text, nullable=False),
        sa.Column("role", sa.Text, nullable=False),
        sa.Column("os_version", sa.Text, nullable=False),
        sa.Column("management_ip", postgresql.INET),
        sa.Column("loopback_ip", postgresql.INET),
        sa.Column("loopback_ipv6", postgresql.INET),
        sa.Column("bgp_as", sa.BigInteger),
        sa.Column("tier", sa.Text, nullable=False),
        sa.Column("seq_in_site", sa.Integer),
        sa.Column("metadata", postgresql.JSONB),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("idx_devices_site", "devices", ["site"])
    op.create_index("idx_devices_vendor", "devices", ["vendor"])
    op.create_index("idx_devices_role", "devices", ["role"])
    op.create_index("idx_devices_tenant", "devices", ["tenant_id"])

    op.create_table(
        "links",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id"),
            nullable=False,
            server_default=sa.text(f"'{DEFAULT_TENANT_ID}'::uuid"),
        ),
        sa.Column("device_a", sa.Text, sa.ForeignKey("devices.hostname"), nullable=False),
        sa.Column("device_b", sa.Text, sa.ForeignKey("devices.hostname"), nullable=False),
        sa.Column("local_interface_a", sa.Text),
        sa.Column("local_interface_b", sa.Text),
        sa.Column("link_type", sa.Text, nullable=False),
        sa.Column("bandwidth_gbps", sa.Double),
        sa.Column("isis_metric", sa.Integer),
        sa.Column("ospf_cost", sa.Integer),
        sa.Column("ip_a", postgresql.INET),
        sa.Column("ip_b", postgresql.INET),
        sa.Column("metadata", postgresql.JSONB),
        sa.UniqueConstraint("device_a", "device_b", "local_interface_a", name="uq_links_endpoint"),
    )
    op.create_index("idx_links_device_a", "links", ["device_a"])
    op.create_index("idx_links_device_b", "links", ["device_b"])
    op.create_index("idx_links_type", "links", ["link_type"])

    op.create_table(
        "customers",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id"),
            nullable=False,
            server_default=sa.text(f"'{DEFAULT_TENANT_ID}'::uuid"),
        ),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("region", sa.Text),
        sa.Column("country", sa.Text),
        sa.Column("language", sa.Text),
        sa.Column("sla_tier", sa.Text),
        sa.Column("contact_methods", postgresql.JSONB),
        sa.Column("contract_state", sa.Text),
        sa.Column("current_nps", sa.Integer),
        sa.Column("contract_monthly_eur", sa.Double),
        sa.Column("metadata", postgresql.JSONB),
        sa.CheckConstraint(
            "sla_tier in ('gold','silver','bronze')", name="customers_tier_chk"
        ),
    )
    op.create_index("idx_customers_tenant", "customers", ["tenant_id"])

    op.create_table(
        "services",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id"),
            nullable=False,
            server_default=sa.text(f"'{DEFAULT_TENANT_ID}'::uuid"),
        ),
        sa.Column("customer_id", sa.Text, sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("service_type", sa.Text),
        sa.Column("primary_path", postgresql.ARRAY(sa.Text)),
        sa.Column("backup_path", postgresql.ARRAY(sa.Text)),
        sa.Column("sla_target_avail", sa.Double),
        sa.Column("sla_target_latency_ms", sa.Double),
        sa.Column("current_sla_state", sa.Text),
        sa.Column("bandwidth_gbps", sa.Double),
        sa.Column("ingress_device", sa.Text),
        sa.Column("egress_device", sa.Text),
        sa.Column("metadata", postgresql.JSONB),
    )
    op.create_index("idx_services_customer", "services", ["customer_id"])

    op.create_table(
        "topology_versions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("seed", sa.Integer, nullable=False),
        sa.Column("profile", sa.Text, nullable=False),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("device_count", sa.Integer),
        sa.Column("link_count", sa.Integer),
        sa.Column("customer_count", sa.Integer),
        sa.Column("service_count", sa.Integer),
        sa.Column("manifest_hash", sa.Text, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("topology_versions")
    op.drop_index("idx_services_customer", table_name="services")
    op.drop_table("services")
    op.drop_index("idx_customers_tenant", table_name="customers")
    op.drop_table("customers")
    op.drop_index("idx_links_type", table_name="links")
    op.drop_index("idx_links_device_b", table_name="links")
    op.drop_index("idx_links_device_a", table_name="links")
    op.drop_table("links")
    op.drop_index("idx_devices_tenant", table_name="devices")
    op.drop_index("idx_devices_role", table_name="devices")
    op.drop_index("idx_devices_vendor", table_name="devices")
    op.drop_index("idx_devices_site", table_name="devices")
    op.drop_table("devices")
    op.drop_table("sites")
