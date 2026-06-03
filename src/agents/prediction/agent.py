"""Alarm Prediction Agent (F5.2). Timer-driven slope detection.

Topic: `tick.5min`. Timeout: 60 s.
"""

from __future__ import annotations

from src.agents._base_agent import BaseLLMAgent
from src.agents.tools import RAG_TOOLS, TWIN_TOOLS


class AlarmPredictionAgent(BaseLLMAgent):
    name = "prediction"
    topics = ("tick.5min",)
    run_timeout_sec = 60
    escalate_on_error = False
    prompt_dir = "prediction"
    reasoning_mode = "concise"

    tools = {**TWIN_TOOLS, **RAG_TOOLS}


__all__ = ["AlarmPredictionAgent"]
