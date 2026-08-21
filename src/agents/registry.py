"""Agent registry + auto-discovery.

Scans `src/agents/*/` for an `agent.py` exposing `build_agent(llm)` plus a
`config.yaml`. The engineer-facing pattern: drop a directory + YAML, the
agent registers itself at service startup.

Audit #8: import failures are surfaced via `discovery_errors` on the
returned registry AND logged through `src.common.structured_log`. A typo
no longer silently makes the agent disappear from `/agents/list`.
"""

from __future__ import annotations

import importlib
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from src.agents._base.agent import BaseAgent
from src.agents._base.llm import LLMClient
from src.common.structured_log import log_error

_AGENTS_DIR = Path(__file__).resolve().parent
_SKIP_DIRS = {"_base", "orchestrator", "__pycache__"}


@dataclass(frozen=True, slots=True)
class AgentSpec:
    name: str
    description: str
    intent_keywords: tuple[str, ...]
    builder: Callable[[LLMClient], BaseAgent]
    config: dict[str, Any]


@dataclass(frozen=True, slots=True)
class DiscoveryError:
    directory: str
    reason: str
    traceback: str


@dataclass
class AgentRegistry:
    _specs: dict[str, AgentSpec] = field(default_factory=dict)
    discovery_errors: list[DiscoveryError] = field(default_factory=list)

    def register(self, spec: AgentSpec) -> None:
        self._specs[spec.name] = spec

    def get(self, name: str) -> AgentSpec | None:
        return self._specs.get(name)

    def names(self) -> list[str]:
        return sorted(self._specs)

    def all(self) -> list[AgentSpec]:
        return [self._specs[n] for n in self.names()]

    def build(self, name: str, llm: LLMClient) -> BaseAgent | None:
        spec = self._specs.get(name)
        if spec is None:
            return None
        return spec.builder(llm)


def discover_agents() -> AgentRegistry:
    """Walk `src/agents/*/` and register every agent that has both a
    `config.yaml` and an `agent.py` exposing `build_agent`. Import failures
    are recorded on the registry (`discovery_errors`) AND logged."""
    registry = AgentRegistry()
    for child in sorted(_AGENTS_DIR.iterdir()):
        if not child.is_dir() or child.name in _SKIP_DIRS or child.name.startswith("."):
            continue
        config_path = child / "config.yaml"
        agent_module = child / "agent.py"
        if not config_path.exists() or not agent_module.exists():
            continue
        try:
            config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        except Exception as err:
            registry.discovery_errors.append(DiscoveryError(
                directory=str(child),
                reason=f"yaml_load_failed: {err}",
                traceback=traceback.format_exc(),
            ))
            log_error("agent_yaml_load_failed", directory=str(child), error=str(err))
            continue
        module_name = f"src.agents.{child.name}.agent"
        try:
            module = importlib.import_module(module_name)
        except Exception as err:
            registry.discovery_errors.append(DiscoveryError(
                directory=str(child),
                reason=f"import_failed: {err}",
                traceback=traceback.format_exc(),
            ))
            log_error("agent_import_failed", directory=str(child), error=str(err))
            continue
        builder = getattr(module, "build_agent", None)
        if not callable(builder):
            registry.discovery_errors.append(DiscoveryError(
                directory=str(child),
                reason="missing build_agent callable",
                traceback="",
            ))
            log_error("agent_missing_build_agent", directory=str(child))
            continue
        registry.register(
            AgentSpec(
                name=str(config.get("name", child.name)),
                description=str(config.get("description", "")),
                intent_keywords=tuple(config.get("intent_keywords") or ()),
                builder=builder,
                config=config,
            )
        )
    return registry
