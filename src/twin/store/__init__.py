"""Twin storage layer.

Iter 4: real Neo4j-backed graph store per `docs_netgraph/04-data_model.md`
+ the user's directive to drop the in-memory fallback. All topology
queries go through `Neo4jStore`.
"""

from __future__ import annotations

from src.twin.store.neo4j_client import Neo4jStore, get_store, reset_store

__all__ = ["Neo4jStore", "get_store", "reset_store"]
