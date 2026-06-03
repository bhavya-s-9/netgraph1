"""Capacity Management Agent (F5.3).

Topic: `tick.5min`. Timeout: 60 s.

Surfaces the data Iter 10 B10 (upgrade roadmap aggregator) consumes.
"""

from __future__ import annotations

from src.agents._base_agent import BaseLLMAgent
from src.agents.tools import RAG_TOOLS, TWIN_TOOLS


class CapacityManagementAgent(BaseLLMAgent):
    name = "capacity"
    topics = ("tick.5min",)
    run_timeout_sec = 60
    escalate_on_error = False
    prompt_dir = "capacity"
    reasoning_mode = "concise"

    tools = {**TWIN_TOOLS, **RAG_TOOLS}


__all__ = ["CapacityManagementAgent"]
