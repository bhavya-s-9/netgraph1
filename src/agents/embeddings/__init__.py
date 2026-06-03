"""Embedding clients (T-VEC for retrieval)."""

from src.agents.embeddings.tvec import (
    EMBEDDING_DIM,
    TVECClient,
    get_tvec_client,
    reset_tvec_client,
)

__all__ = [
    "EMBEDDING_DIM",
    "TVECClient",
    "get_tvec_client",
    "reset_tvec_client",
]
