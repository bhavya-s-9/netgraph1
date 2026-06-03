"""wiki_embeddings + rag_documents (Iter 7 pgvector retrieval).

Revision ID: 0004_wiki_and_rag_embeddings
Revises: 0003_service_class_and_path
Create Date: 2026-06-01

Per `docs_netgraph/04-data_model.md` § wiki_embeddings + rag_documents
and `docs_netgraph/07-wiki_spec.md` § Embedding refresh / Retrieval surface.

T-VEC embeddings are 768-dim per the spec.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_wiki_and_rag_embeddings"
down_revision: str | None = "0003_service_class_and_path"
branch_labels: str | None = None
depends_on: str | None = None

# T-VEC embedding dimensionality. Pinned here so a future model swap is a
# single-place change + migration.
EMBEDDING_DIM: int = 768

WIKI_PAGE_KINDS: tuple[str, ...] = (
    "node", "situation", "pattern", "fault", "vendor", "customer", "runbook",
)

RAG_SOURCE_TYPES: tuple[str, ...] = (
    "runbook", "rfc", "vendor_doc", "sop", "cve",
)


def upgrade() -> None:
    # pgvector extension. Idempotent — Postgres image must have the
    # extension available (vanilla `postgres:16` does not; `pgvector/
    # pgvector:pg16` does, per docs_netgraph/00-setup_guide.md).
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # ---- wiki_embeddings ----
    op.create_table(
        "wiki_embeddings",
        sa.Column("page_id", sa.Text, primary_key=True),
        sa.Column("page_path", sa.Text, nullable=False),
        sa.Column("page_kind", sa.Text, nullable=False),
        sa.Column("page_title", sa.Text),
        sa.Column("content_hash", sa.Text, nullable=False),
        sa.Column(
            "embedding",
            sa.dialects.postgresql.ARRAY(sa.Float).with_variant(
                # pgvector type — Alembic doesn't know the VECTOR type
                # natively, so we declare it as a raw SQL type. The ARRAY
                # fallback above is just a type hint; the column is created
                # via the explicit DDL below.
                sa.Text, "postgresql",
            ),
            nullable=False,
        ),
        sa.Column("metadata", postgresql.JSONB),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    # Drop the placeholder column SQLAlchemy created and recreate as
    # native VECTOR(N).
    op.execute(f"ALTER TABLE wiki_embeddings DROP COLUMN embedding")
    op.execute(
        f"ALTER TABLE wiki_embeddings ADD COLUMN embedding vector({EMBEDDING_DIM}) NOT NULL"
    )
    # Page-kind enforcement via CHECK.
    kinds_csv = ", ".join(f"'{k}'" for k in WIKI_PAGE_KINDS)
    op.create_check_constraint(
        "ck_wiki_page_kind",
        "wiki_embeddings",
        f"page_kind IN ({kinds_csv})",
    )
    op.create_index("idx_wiki_kind", "wiki_embeddings", ["page_kind"])
    op.create_index("idx_wiki_path", "wiki_embeddings", ["page_path"])
    # IVF-flat cosine index. lists=100 is fine up to ~10k rows; revisit
    # if the wiki grows past that.
    op.execute(
        "CREATE INDEX idx_wiki_embedding "
        "ON wiki_embeddings USING ivfflat (embedding vector_cosine_ops) "
        "WITH (lists = 100)"
    )

    # ---- rag_documents ----
    op.create_table(
        "rag_documents",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("source_type", sa.Text, nullable=False),
        sa.Column("source_path", sa.Text, nullable=False),
        sa.Column("title", sa.Text),
        sa.Column("chunk_index", sa.Integer, nullable=False, server_default="0"),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("content_hash", sa.Text, nullable=False),
        sa.Column("metadata", postgresql.JSONB),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.execute(
        f"ALTER TABLE rag_documents ADD COLUMN embedding vector({EMBEDDING_DIM}) NOT NULL"
    )
    src_csv = ", ".join(f"'{s}'" for s in RAG_SOURCE_TYPES)
    op.create_check_constraint(
        "ck_rag_source_type",
        "rag_documents",
        f"source_type IN ({src_csv})",
    )
    op.create_index("idx_rag_source_type", "rag_documents", ["source_type"])
    op.create_unique_constraint(
        "uq_rag_source_chunk", "rag_documents", ["source_path", "chunk_index"],
    )
    op.execute(
        "CREATE INDEX idx_rag_embedding "
        "ON rag_documents USING ivfflat (embedding vector_cosine_ops) "
        "WITH (lists = 100)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_rag_embedding")
    op.drop_constraint("uq_rag_source_chunk", "rag_documents", type_="unique")
    op.drop_index("idx_rag_source_type", table_name="rag_documents")
    op.drop_constraint("ck_rag_source_type", "rag_documents", type_="check")
    op.drop_table("rag_documents")

    op.execute("DROP INDEX IF EXISTS idx_wiki_embedding")
    op.drop_index("idx_wiki_path", table_name="wiki_embeddings")
    op.drop_index("idx_wiki_kind", table_name="wiki_embeddings")
    op.drop_constraint("ck_wiki_page_kind", "wiki_embeddings", type_="check")
    op.drop_table("wiki_embeddings")
    # Do NOT drop the extension — other tables may reference it later.
