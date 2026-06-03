"""Async LLM client.

Talks to a LiteLLM proxy over its OpenAI-compatible `/v1/chat/completions`
endpoint via httpx. Avoids hard-importing `litellm` so tests can run
against an httpx mock without the full Python SDK installed.

D8 fold-in (2026-06-01): `reasoning_mode ∈ {"concise", "explainable"}`
maps to a model alias; the LiteLLM proxy resolves it to the right
backend model (e.g. concise → gpt-oss-7b, explainable → gpt-oss-120b).

Per `docs_netgraph/06-agent_orchestration.md` § "Tool-call protocol".
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from src.common.config import settings
from src.common.logging import logger

ReasoningMode = Literal["concise", "explainable"]

# Per-mode model aliases sent to the LiteLLM proxy. The proxy is
# typically configured to resolve these to a smaller / larger backend
# (concise → faster, explainable → richer). If the proxy doesn't have
# these aliases, fall back to `settings.llm_model` so reasoning_mode
# doesn't 503 — the operator can configure real aliases later.
_DEFAULT_MODE_TO_MODEL: dict[ReasoningMode, str] = {
    "concise": "gpt-oss-concise",
    "explainable": "gpt-oss-explainable",
}


def _resolve_mode_model(mode: ReasoningMode, fallback: str) -> str:
    """Return the proxy alias for `mode`, falling back to the default
    model when the proxy hasn't been configured with aliases yet.

    The fallback is gated by an environment-controlled allowlist —
    if `settings.llm_mode_aliases_enabled` is False (default in
    config), we always return `fallback` so the system works against
    a stock OpenAI-compatible endpoint that only knows the configured
    model name."""
    if not settings.llm_mode_aliases_enabled:
        return fallback
    return _DEFAULT_MODE_TO_MODEL.get(mode, fallback)


@dataclass(slots=True)
class LLMResponse:
    """Structured LLM call result."""

    content: str
    prompt_tokens: int
    completion_tokens: int
    model: str
    # Parsed envelope per `TOOL_CALL_ENVELOPE_SCHEMA` when the prompt
    # requested JSON; None otherwise.
    parsed: dict[str, Any] | None = None
    finish_reason: str | None = None


class LLMError(Exception):
    """LLM call failed (HTTP error, bad JSON, schema mismatch)."""


class LLMClient:
    """Async LiteLLM client. Thin httpx wrapper."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        default_model: str | None = None,
        timeout_sec: float | None = None,
    ) -> None:
        self._base = (base_url or settings.litellm_base_url).rstrip("/")
        self._key = api_key or settings.litellm_api_key
        self._default_model = default_model or settings.llm_model
        # Honour `LLM_TIMEOUT` / `LLM_TIMEOUT_SEC` from .env when set.
        self._timeout = (
            timeout_sec if timeout_sec is not None
            else float(settings.llm_timeout_sec)
        )
        # Lazy: a single httpx.AsyncClient is created on first use and
        # reused; closed on shutdown via `aclose()`.
        self._http: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._http is None or self._http.is_closed:
            self._http = httpx.AsyncClient(
                base_url=self._base,
                headers={
                    "Authorization": f"Bearer {self._key}",
                    "Content-Type": "application/json",
                },
                timeout=self._timeout,
            )
        return self._http

    async def aclose(self) -> None:
        if self._http is not None and not self._http.is_closed:
            await self._http.aclose()

    def _resolve_model(
        self, *, reasoning_mode: ReasoningMode | None, override_model: str | None,
    ) -> str:
        if override_model is not None:
            return override_model
        if reasoning_mode is not None:
            return _resolve_mode_model(reasoning_mode, self._default_model)
        return self._default_model

    async def complete(
        self,
        *,
        messages: list[dict[str, Any]],
        response_format: str = "text",
        tools: list[dict[str, Any]] | None = None,
        reasoning_mode: ReasoningMode | None = None,
        model: str | None = None,
        temperature: float = 0.1,
    ) -> LLMResponse:
        """Issue one chat-completion request.

        `response_format="json"` instructs the proxy to enforce JSON via
        the OpenAI `response_format={"type": "json_object"}` field.
        The returned `LLMResponse.parsed` is the decoded JSON.
        """
        # Path matches the OpenAI Python SDK convention: base_url is the
        # host (optionally including a version prefix), the SDK appends
        # `/chat/completions`. Some proxies route `/chat/completions` and
        # 503 on `/v1/chat/completions` — keep parity with the SDK.
        url = "/chat/completions"
        body: dict[str, Any] = {
            "model": self._resolve_model(
                reasoning_mode=reasoning_mode, override_model=model,
            ),
            "messages": messages,
            "temperature": temperature,
        }
        if response_format == "json":
            body["response_format"] = {"type": "json_object"}
        if tools:
            body["tools"] = tools
        client = self._get_client()
        # One retry on transient 5xx (nginx 502/503/504 are common
        # during LiteLLM proxy restarts + autoscale) + on connect /
        # timeout errors. 4xx are not retried — those are caller bugs.
        import asyncio as _asyncio
        resp = None
        last_resp_status: int | None = None
        last_resp_body: str = ""
        last_exc: Exception | None = None
        for attempt in (1, 2):
            try:
                resp = await client.post(url, json=body)
            except httpx.HTTPError as exc:
                last_exc = exc
                resp = None
                if attempt == 2:
                    raise LLMError(f"LLM request failed: {exc}") from exc
                await _asyncio.sleep(1.0)
                continue
            if resp.status_code < 500:
                break
            last_resp_status = resp.status_code
            last_resp_body = resp.text[:300]
            if attempt == 2:
                raise LLMError(
                    f"LLM HTTP {last_resp_status} after retry: {last_resp_body}"
                )
            await _asyncio.sleep(1.0)
        assert resp is not None
        if resp.status_code >= 400:
            raise LLMError(
                f"LLM HTTP {resp.status_code}: {resp.text[:300]}"
            )
        data = resp.json()
        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        content = str(msg.get("content") or "")
        usage = data.get("usage") or {}

        parsed: dict[str, Any] | None = None
        if response_format == "json" and content:
            try:
                parsed = json.loads(content)
            except json.JSONDecodeError as exc:
                raise LLMError(f"LLM returned non-JSON: {exc}") from exc

        return LLMResponse(
            content=content,
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            model=str(data.get("model") or body["model"]),
            parsed=parsed,
            finish_reason=str(choice.get("finish_reason") or "") or None,
        )


_client: LLMClient | None = None


def get_client() -> LLMClient:
    global _client
    if _client is None:
        _client = LLMClient()
    return _client


def reset_client() -> None:
    """Drop the singleton (test helper). Caller should `aclose()` first."""
    global _client
    _client = None


__all__ = [
    "LLMClient",
    "LLMError",
    "LLMResponse",
    "ReasoningMode",
    "get_client",
    "reset_client",
]
