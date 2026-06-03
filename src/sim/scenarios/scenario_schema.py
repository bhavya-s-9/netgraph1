"""Pydantic schema for chained-scenario YAML files under `data/scenarios/`.

Spec: `docs_netgraph/02-scenarios_catalogue.md`. A scenario is an ordered
list of fault-injection steps with offsets. Targets are resolved at run
time via selectors so the same scenario survives a topology re-roll.

This module is data layer only — it declares the shape and validates a
loaded YAML against it. The runner (engine + REST endpoints) is a
separate Iter 9 deliverable owned by main chat. Once that lands, the
runner imports `load_scenarios()` and consumes `Scenario` instances.

Loader behaviour:
- Reads every `*.yaml` under `data/scenarios/` at startup (Iter 9 runtime).
- Validates each via `Scenario`. Any failure refuses to register the
  scenario and logs the path + Pydantic error; the rest still load.
- Returns `{scenario_id: Scenario}` keyed by `id`.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Scope = Literal["device", "site", "city", "region", "global"]
SelectorKind = Literal[
    "by_self",
    "by_hostname",
    "by_role_in_site",
    "by_random_in_site",
    "by_role_in_region",
    "by_random_in_region",
    "by_role_global",
    "by_random_global",
    "by_neighbour",
    "by_link_endpoint",
]

# Same identifier shape as the fault catalogue.
SCENARIO_ID_RE = re.compile(r"^[a-z][a-z0-9_]+$")


class Selector(BaseModel):
    """How a step picks its target at scenario start.

    The runner evaluates selectors deterministically given a seed. Selector
    legality vs. the scenario's `scope` is enforced in `Scenario.validate_steps`.
    """

    model_config = ConfigDict(extra="forbid")

    kind: SelectorKind
    # Required for by_role_* + by_random_in_* (optional for pure random).
    role: str | None = None
    # Required for by_*_in_region when scope=global.
    region: str | None = None
    # Only for by_hostname (discouraged outside user-saved one-offs).
    hostname: str | None = None
    # For by_neighbour / by_link_endpoint.
    of_step: int | None = Field(default=None, ge=0)
    # For by_neighbour.
    hops: int | None = Field(default=None, ge=1)
    # For by_link_endpoint.
    end: Literal["near", "other"] | None = None

    @model_validator(mode="after")
    def _check_kind_specific(self) -> Selector:
        k = self.kind
        if k == "by_hostname" and not self.hostname:
            raise ValueError("by_hostname requires `hostname`")
        if k in ("by_role_in_site", "by_role_in_region", "by_role_global") and not self.role:
            raise ValueError(f"{k} requires `role`")
        if k in ("by_role_in_region", "by_random_in_region") and not self.region:
            # `region` may be supplied at scope-binding time by the runner
            # when scope != global; the validator here cannot resolve that,
            # so only enforce when the scenario's scope is global. We
            # re-check at the scenario level.
            pass
        if k == "by_neighbour" and (self.of_step is None or self.hops is None):
            raise ValueError("by_neighbour requires `of_step` and `hops`")
        if k == "by_link_endpoint" and (self.of_step is None or self.end is None):
            raise ValueError("by_link_endpoint requires `of_step` and `end`")
        return self


class Step(BaseModel):
    """One fault-injection step in a scenario."""

    model_config = ConfigDict(extra="forbid")

    offset_seconds: Annotated[int, Field(ge=0)]
    fault_id: str
    selector: Selector
    interface_selector: Selector | None = None
    duration_seconds: int | None = Field(default=None, ge=0)

    @field_validator("fault_id")
    @classmethod
    def _fault_id_shape(cls, v: str) -> str:
        if not SCENARIO_ID_RE.match(v):
            raise ValueError(f"fault_id must match {SCENARIO_ID_RE.pattern}; got {v!r}")
        return v


class DefaultTarget(BaseModel):
    """How the runner picks the scenario's `$self` device."""

    model_config = ConfigDict(extra="forbid")

    selector: Selector


# Selector legality per scope. Enforced at scenario validation time so
# bad scenarios refuse to load instead of failing at run time.
_LEGAL_SELECTORS_BY_SCOPE: dict[Scope, frozenset[SelectorKind]] = {
    "device": frozenset({"by_self"}),
    "site": frozenset({"by_self", "by_role_in_site", "by_random_in_site",
                       "by_neighbour", "by_link_endpoint"}),
    "city": frozenset({"by_self", "by_role_in_site", "by_random_in_site",
                       "by_neighbour", "by_link_endpoint"}),
    "region": frozenset({"by_self", "by_role_in_site", "by_random_in_site",
                         "by_role_in_region", "by_random_in_region",
                         "by_neighbour", "by_link_endpoint"}),
    "global": frozenset({
        "by_self", "by_hostname",
        "by_role_in_site", "by_random_in_site",
        "by_role_in_region", "by_random_in_region",
        "by_role_global", "by_random_global",
        "by_neighbour", "by_link_endpoint",
    }),
}


class Scenario(BaseModel):
    """One scenario file."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    scope: Scope
    description: str | None = None
    tags: list[str] = Field(default_factory=list)
    default_target: DefaultTarget
    steps: list[Step] = Field(min_length=1)

    @field_validator("id")
    @classmethod
    def _id_shape(cls, v: str) -> str:
        if not SCENARIO_ID_RE.match(v):
            raise ValueError(f"id must match {SCENARIO_ID_RE.pattern}; got {v!r}")
        return v

    @model_validator(mode="after")
    def _check_step_selectors(self) -> Scenario:
        legal = _LEGAL_SELECTORS_BY_SCOPE[self.scope]
        for i, step in enumerate(self.steps):
            if step.selector.kind not in legal:
                raise ValueError(
                    f"step {i}: selector {step.selector.kind!r} is not legal "
                    f"for scope {self.scope!r} (legal: {sorted(legal)})"
                )
            # `by_neighbour` / `by_link_endpoint` must reference an earlier step.
            ref = step.selector.of_step
            if ref is not None and ref >= i:
                raise ValueError(
                    f"step {i}: selector references step {ref}, which is not earlier"
                )
            # Region must be present on region selectors when scope is global.
            if (
                self.scope == "global"
                and step.selector.kind in ("by_role_in_region", "by_random_in_region")
                and not step.selector.region
            ):
                raise ValueError(
                    f"step {i}: scope=global requires `region` on {step.selector.kind}"
                )
        return self


def load_scenarios(scenarios_dir: Path) -> dict[str, Scenario]:
    """Load every `*.yaml` under `scenarios_dir`.

    Bad files are logged + skipped so one broken scenario does not block
    the rest. Returns `{scenario.id: Scenario}`.
    """
    # Local import so this module remains importable in environments
    # that strip PyYAML (e.g. tooling that just wants the types).
    import yaml  # type: ignore[import-untyped]  # noqa: PLC0415

    from src.common.logging import logger  # noqa: PLC0415

    log = logger.bind(process="sim", component="scenarios")
    out: dict[str, Scenario] = {}
    if not scenarios_dir.exists():
        log.warning("scenarios dir missing", path=str(scenarios_dir))
        return out
    for path in sorted(scenarios_dir.glob("*.yaml")):
        try:
            with path.open("r", encoding="utf-8") as f:
                raw = yaml.safe_load(f)
            scenario = Scenario.model_validate(raw)
        except Exception as exc:
            log.error("scenario load failed", path=str(path), error=str(exc))
            continue
        if scenario.id in out:
            log.error("scenario id collision", path=str(path), id=scenario.id)
            continue
        out[scenario.id] = scenario
        log.info("scenario loaded", id=scenario.id, steps=len(scenario.steps))
    return out


__all__ = [
    "DefaultTarget",
    "Scenario",
    "Scope",
    "Selector",
    "SelectorKind",
    "Step",
    "load_scenarios",
]
