"""initial — tenants, users, idempotency_cache, default tenant row

Revision ID: 0001_initial
Revises:
Create Date: 2026-05-27

Per `docs_netgraph/04-data_model.md` (tenants, users) +
`docs_netgraph/04-schema_addenda.md` (idempotency_cache) +
`docs_netgraph/04-tenant_propagation.md` (default tenant seed).
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None

DEFAULT_TENANT_ID = "00000000-0000-0000-0000-000000000001"


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "tenants",
        sa.Column(
            "id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("name", sa.Text, nullable=False, unique=True),
        sa.Column("display_name", sa.Text),
        sa.Column(
            "status",
            sa.Text,
            nullable=False,
            server_default=sa.text("'active'"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("metadata", sa.dialects.postgresql.JSONB),
        sa.CheckConstraint(
            "status in ('active','suspended','archived')", name="tenants_status_chk"
        ),
    )

    op.create_table(
        "users",
        sa.Column(
            "id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "tenant_id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id"),
            nullable=False,
            server_default=sa.text(f"'{DEFAULT_TENANT_ID}'::uuid"),
        ),
        sa.Column("username", sa.Text, unique=True, nullable=False),
        sa.Column("role", sa.Text, nullable=False),
        sa.Column("password_hash", sa.Text),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role in ('operator','auditor','admin')", name="users_role_chk"
        ),
    )

    op.create_table(
        "idempotency_cache",
        sa.Column("key", sa.Text, primary_key=True),
        sa.Column("endpoint", sa.Text, primary_key=True),
        sa.Column("request_hash", sa.Text, nullable=False),
        sa.Column("response_status", sa.Integer, nullable=False),
        sa.Column("response_body", sa.dialects.postgresql.JSONB),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "idx_idempotency_expires", "idempotency_cache", ["expires_at"]
    )

    op.execute(
        f"""
        INSERT INTO tenants (id, name, display_name, status)
        VALUES ('{DEFAULT_TENANT_ID}', 'default', 'Default Tenant', 'active')
        ON CONFLICT (id) DO NOTHING
        """
    )


def downgrade() -> None:
    op.drop_index("idx_idempotency_expires", table_name="idempotency_cache")
    op.drop_table("idempotency_cache")
    op.drop_table("users")
    op.drop_table("tenants")
