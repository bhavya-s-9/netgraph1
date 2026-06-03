"""Per-agent tool modules.

Agents import the bindings they need from these modules and pass them
into `tool_loop()`. Every tool follows the contract:

  async def <tool_impl>(**kwargs, scope_devices: list[str] | None = None) -> dict

D5 NetoAI parity (2026-06-01): every tool accepts `scope_devices` and
filters its output to the operator's scope. Tools that genuinely need
to query outside the scope (e.g. global fault forecasting) document that
explicitly.

D6 NetoAI parity (2026-06-01): tools that look up a device by hostname
fall through to a Levenshtein fuzzy match (≤2 edit distance) when the
exact hostname is unknown, and return a suggestion rather than 404.
"""

from __future__ import annotations

from src.agents.tools._clients import (
    get_ingest_client,
    get_napi_client,
    get_twin_client,
    reset_clients,
)
from src.agents.tools.napi_tools import (
    NAPI_TOOLS,
    napi_create_plan,
    napi_dry_run,
    napi_list_intents,
    napi_render,
)
from src.agents.tools.path_tools import (
    PATH_TOOLS,
    twin_k_shortest_paths,
    twin_sellable_bandwidth,
    twin_upgrade_roadmap,
)
from src.agents.tools.rag_tools import RAG_TOOLS, rag_retrieve
from src.agents.tools.twin_tools import (
    TWIN_TOOLS,
    twin_alternate_paths,
    twin_customer_services,
    twin_get_device,
    twin_impact,
    twin_neighbours,
    twin_services_on_device,
    twin_shortest_path,
    twin_what_if,
)
from src.agents.tools.wiki_tools import WIKI_TOOLS, wiki_retrieve

ALL_TOOLS = {**TWIN_TOOLS, **NAPI_TOOLS, **WIKI_TOOLS, **RAG_TOOLS, **PATH_TOOLS}


__all__ = [
    "ALL_TOOLS",
    "NAPI_TOOLS",
    "PATH_TOOLS",
    "RAG_TOOLS",
    "TWIN_TOOLS",
    "WIKI_TOOLS",
    "get_ingest_client",
    "get_napi_client",
    "get_twin_client",
    "napi_create_plan",
    "napi_dry_run",
    "napi_list_intents",
    "napi_render",
    "rag_retrieve",
    "reset_clients",
    "twin_alternate_paths",
    "twin_customer_services",
    "twin_get_device",
    "twin_impact",
    "twin_k_shortest_paths",
    "twin_neighbours",
    "twin_sellable_bandwidth",
    "twin_services_on_device",
    "twin_shortest_path",
    "twin_upgrade_roadmap",
    "twin_what_if",
    "wiki_retrieve",
]
