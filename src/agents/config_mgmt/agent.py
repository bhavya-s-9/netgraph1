"""Config Management Agent (F5.4).

Topics: `tick.5min`, `drift.detected`.
Timeout: 90 s.
"""

from __future__ import annotations

from src.agents._base_agent import BaseLLMAgent
from src.agents.tools import NAPI_TOOLS, RAG_TOOLS, TWIN_TOOLS, WIKI_TOOLS


class ConfigManagementAgent(BaseLLMAgent):
    name = "config_mgmt"
    topics = ("tick.5min", "drift.detected")
    run_timeout_sec = 90
    escalate_on_error = False
    prompt_dir = "config_mgmt"
    reasoning_mode = "concise"

    tools = {**TWIN_TOOLS, **NAPI_TOOLS, **WIKI_TOOLS, **RAG_TOOLS}


__all__ = ["ConfigManagementAgent"]
