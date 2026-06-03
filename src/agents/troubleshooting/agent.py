"""Troubleshooting Agent — RCA from alarm to plan with confidence (F5.1).

Topic: `situation.promoted`.
Timeout: 180 s (NF1.4 in `00-project_requirements.md`).
"""

from __future__ import annotations

from src.agents._base_agent import BaseLLMAgent
from src.agents.tools import (
    NAPI_TOOLS,
    RAG_TOOLS,
    TWIN_TOOLS,
    WIKI_TOOLS,
)


class TroubleshootingAgent(BaseLLMAgent):
    name = "troubleshooting"
    topics = ("situation.promoted",)
    run_timeout_sec = 180
    escalate_on_error = True
    prompt_dir = "troubleshooting"
    reasoning_mode = "explainable"

    tools = {
        **TWIN_TOOLS,
        **NAPI_TOOLS,
        **WIKI_TOOLS,
        **RAG_TOOLS,
    }


__all__ = ["TroubleshootingAgent"]
