"""Generalist agent -- the on-call NOC for the EP team.

Registers every solver + twin tool we have, plus the live event-bus
reader. Permissive system prompt, high tool_cap. The orchestrator's NL
router falls back to this agent when no specialist matches, or when a
prompt spans 3+ specialists (multi-intent), or when the operator just
wants someone to "look at the network and tell me what's happening".
"""
