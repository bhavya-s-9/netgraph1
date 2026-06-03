"""Network Planning Agent (F5.6).

Topic: `what_if.requested`.
Timeout: 300 s.

Reads the what-if engine + RAG corpus; emits structured recommendations.
The NetoAI "Top 5 Paths" + sellable-bandwidth narration both flow
through this agent in Iter 12 once the dedicated `/twin/what-if/narrate`
endpoint and Iter 10 algorithms land.
"""

from __future__ import annotations

from src.agents._base_agent import BaseLLMAgent
from src.agents.tools import NAPI_TOOLS, RAG_TOOLS, TWIN_TOOLS, WIKI_TOOLS


class PlanningAgent(BaseLLMAgent):
    name = "planning"
    topics = ("what_if.requested",)
    run_timeout_sec = 300
    escalate_on_error = False
    prompt_dir = "planning"
    reasoning_mode = "explainable"

    tools = {**TWIN_TOOLS, **NAPI_TOOLS, **WIKI_TOOLS, **RAG_TOOLS}


__all__ = ["PlanningAgent"]
