"""Application configuration via Pydantic settings.

Each process imports `settings` and reads the fields it needs. All env-vars
documented in `.env.example` map here. Defaults are dev-safe; production
expects every secret to be overridden.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]
LogFormat = Literal["json", "text"]
AuthProvider = Literal["local", "oidc"]


class Settings(BaseSettings):
    """Top-level NetGraph settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- LLM proxy
    litellm_base_url: str = "http://localhost:4000"
    litellm_api_key: str = "replace-me"
    # Accept both `LLM_MODEL` (canonical) and `LITELLM_MODEL` (the name
    # several operator .env files already use) so an existing config
    # doesn't silently fall back to the default.
    llm_model: str = Field(
        default="gpt-oss-120b",
        validation_alias=AliasChoices("llm_model", "litellm_model"),
    )
    llm_max_tool_rounds: int = 8
    # Same dual-name treatment for the timeout; default mirrors
    # `LLMClient.__init__(timeout_sec=60.0)`.
    llm_timeout_sec: float = Field(
        default=60.0,
        validation_alias=AliasChoices("llm_timeout_sec", "llm_timeout"),
    )
    # When True, `reasoning_mode={concise,explainable}` sends
    # `gpt-oss-concise` / `gpt-oss-explainable` as the model name —
    # the LiteLLM proxy must resolve those aliases. When False (the
    # default), reasoning_mode is honoured by the agent layer but the
    # LLM request always uses `llm_model`, so a stock OpenAI-compatible
    # endpoint without alias rules still works.
    llm_mode_aliases_enabled: bool = False

    # --- Embeddings
    embedding_model_id: str = "NetoAI/T-VEC"

    # --- Postgres
    postgres_dsn: str = "postgresql://netgraph:netgraph@localhost:5432/netgraph"

    # --- Neo4j
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_username: str = "neo4j"
    neo4j_password: str = "replace-me"
    neo4j_database: str = "netgraph"

    # --- Inter-service
    inter_service_key: str = "local-dev-shared-key"

    # --- Verdict oracle (ADR-0016: 8106 on Windows hosts to avoid http.sys)
    judge_enabled: bool = True
    judge_host: str = "127.0.0.1"
    judge_port: int = 8106
    judge_key: str = "replace-me"

    # --- Sim
    sim_seed: int = 1337
    sim_profile: Literal["lite", "standard", "full"] = "standard"
    sim_telemetry_interval_ms: int = 100

    # --- Tenancy
    single_tenant_mode: bool = True
    default_tenant_id: str = "00000000-0000-0000-0000-000000000001"

    # --- Operations
    log_level: LogLevel = "INFO"
    log_format: LogFormat = "json"
    ingest_dedup_window_sec: int = 60
    twin_reconverge_sla_sec: int = 60
    wiki_promotion_enabled: bool = True
    # Iter 4 deep-gap C (2026-06-01) — historian backend. Default stays
    # "memory" so the existing fast unit tests don't require a live
    # Postgres; production swaps to "postgres" via INGEST_TELEMETRY_BACKEND.
    telemetry_backend: Literal["memory", "postgres"] = "memory"

    # --- Display
    region: str = "EU"
    tenant_name: str = "default"

    # --- Auth
    auth_provider: AuthProvider = "local"
    session_ttl_hours: int = 8
    session_absolute_max_hours: int = 24

    # --- Ports
    port_sim: int = 8001
    port_ingest: int = 8002
    port_twin: int = 8003
    port_napi: int = 8004
    # ADR-0016: 8005 reserved by Windows http.sys on some hosts; shifted +100.
    port_agents: int = 8105
    port_verdict: int = 8106
    # ADR-0016: Operator Console on 3030 + Sim Console on 3001 (both Vite).
    port_ui: int = 3030
    port_sim_ui: int = 3001

    # --- Convenience
    @property
    def sim_base(self) -> str:
        return f"http://127.0.0.1:{self.port_sim}"

    @property
    def ingest_base(self) -> str:
        return f"http://127.0.0.1:{self.port_ingest}"

    @property
    def twin_base(self) -> str:
        return f"http://127.0.0.1:{self.port_twin}"

    @property
    def napi_base(self) -> str:
        return f"http://127.0.0.1:{self.port_napi}"

    @property
    def agents_base(self) -> str:
        return f"http://127.0.0.1:{self.port_agents}"

    @property
    def verdict_base(self) -> str:
        return f"http://127.0.0.1:{self.port_verdict}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-singleton settings."""
    return Settings()


settings = get_settings()


# Service registry keyed by short name. Used by start.py and inter-service clients.
SERVICE_REGISTRY: dict[str, dict[str, int | str]] = {
    "sim": {"port": settings.port_sim, "module": "src.sim.main:app"},
    "ingest": {"port": settings.port_ingest, "module": "src.ingest.main:app"},
    "twin": {"port": settings.port_twin, "module": "src.twin.main:app"},
    "napi": {"port": settings.port_napi, "module": "src.napi.main:app"},
    "agents": {"port": settings.port_agents, "module": "src.agents.main:app"},
    "verdict_oracle": {
        "port": settings.port_verdict,
        "module": "src.verdict_oracle.main:app",
    },
}

# Public paths that bypass tenant + inter-service auth middleware.
PUBLIC_PATHS: frozenset[str] = frozenset(
    {
        "/health",
        "/ready",
        "/metrics",
        "/docs",
        "/openapi.json",
        "/redoc",
    }
)


def is_public_path(path: str) -> bool:
    """Return True if the request path is public (auth-free)."""
    if path in PUBLIC_PATHS:
        return True
    return any(path.startswith(p + "/") for p in PUBLIC_PATHS)


__all__ = [
    "PUBLIC_PATHS",
    "SERVICE_REGISTRY",
    "Settings",
    "get_settings",
    "is_public_path",
    "settings",
]
