"""LLM registry — catalogue of available models the operator can pick.

Reads env variables of the form:
    LLM_MODEL   + LITELLM_API_KEY   → primary model (existing setup)
    LLM_MODEL2  + LITELLM_API_KEY2  → second model
    LLM_MODEL3  + LITELLM_API_KEY3  → third, and so on

Both models share `LITELLM_BASE_URL` (same Orange internal LiteLLM proxy —
only the model name + key change per lab entry).

Names for the UI dropdown are the raw model strings (e.g. `gpt-oss-120b`,
`google/gemma-4-31b-it`). If you need a friendlier label later, extend
`_pretty_name` here — nothing else needs to change.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any


DEFAULT_MODEL_ENV = "NETGRAPH_DEFAULT_MODEL"


@dataclass(frozen=True, slots=True)
class ModelSpec:
    name: str              # display name (== raw model id in v2)
    model_id: str          # what LiteLLM expects (may add `openai/` prefix)
    api_base: str | None
    api_key: str | None

    def to_public_dict(self) -> dict[str, Any]:
        """Shape returned by /agents/models — NEVER include the api_key."""
        return {
            "name": self.name,
            "model_id": self.model_id,
            "api_base": self.api_base,
            "has_key": bool(self.api_key),
        }


def _prefix_openai_if_bare(model: str, base_url: str | None) -> str:
    """When we're pointed at a custom OpenAI-compatible proxy (Orange's
    internal LiteLLM), every model reaches the proxy via the OpenAI wire
    contract — so LiteLLM needs `openai/` as its provider prefix.

    A bare id like `gpt-oss-120b` becomes `openai/gpt-oss-120b`. A vendor-
    namespaced id like `google/gemma-4-31b-it` becomes
    `openai/google/gemma-4-31b-it` — the leading `google/` is part of the
    model name the proxy expects, NOT a LiteLLM provider hint (that trips
    LiteLLM into trying Vertex AI, which fails with `LLM Provider NOT
    provided` because we aren't Vertex-authed).

    Only skip prefixing when the caller has explicitly written a real
    LiteLLM provider prefix (`openai/`, `anthropic/`, `azure/`, `bedrock/`,
    `vertex_ai/`, `hosted_vllm/`, etc.) — in that case they know what
    they're doing.
    """
    if not base_url:
        return model
    real_providers = (
        "openai/", "anthropic/", "azure/", "bedrock/", "vertex_ai/",
        "hosted_vllm/", "ollama/", "cohere/", "together_ai/", "groq/",
    )
    if model.startswith(real_providers):
        return model
    return f"openai/{model}"


def discover_models() -> dict[str, ModelSpec]:
    """Read env, return `{display_name -> ModelSpec}` for every configured slot.

    Slot 1 uses `LLM_MODEL` + `LITELLM_API_KEY` (unsuffixed — matches the
    project's pre-existing convention). Slots 2..N use suffix `N`
    (`LLM_MODEL2` + `LITELLM_API_KEY2`, etc.). Base URL is shared.
    Slots with a missing model name are skipped silently.
    """
    base_url = os.environ.get("LITELLM_BASE_URL")
    out: dict[str, ModelSpec] = {}
    # Scan slot 1 first (unsuffixed), then 2..9.
    for suffix in ("", "2", "3", "4", "5", "6", "7", "8", "9"):
        model = os.environ.get(f"LLM_MODEL{suffix}")
        key = os.environ.get(f"LITELLM_API_KEY{suffix}")
        if not model:
            continue
        # Note: an empty key is allowed here — some internal proxies don't
        # require auth in dev. The LiteLLM call will surface the error if
        # the endpoint actually rejects it.
        spec = ModelSpec(
            name=model,
            model_id=_prefix_openai_if_bare(model, base_url),
            api_base=base_url,
            api_key=key or None,
        )
        # If two slots point at the same model name, later wins (rare, but
        # honest — the operator probably intended the second entry).
        out[spec.name] = spec
    return out


def default_model_name(models: dict[str, ModelSpec]) -> str | None:
    """Pick the default model — env override wins, else first slot."""
    env_default = os.environ.get(DEFAULT_MODEL_ENV)
    if env_default and env_default in models:
        return env_default
    if models:
        return next(iter(models))
    return None


__all__ = [
    "DEFAULT_MODEL_ENV",
    "ModelSpec",
    "default_model_name",
    "discover_models",
]
